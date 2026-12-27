#!/usr/bin/env python3
"""Non-blocking, on-demand PulseAudio-to-CRAS FIFO bridge for ChromiumOS Super."""

import errno
import fcntl
import os
import select
import signal
import sys
import time

PA_FIFO = sys.argv[1] if len(sys.argv) > 1 else "/run/superos-audio/playback.pcm"
CRAS_FIFO = sys.argv[2] if len(sys.argv) > 2 else "/run/superos-audio/cras.pcm"

RATE = 48000
FRAME_BYTES = 4          # 2 channels * 16-bit (s16le)
BYTES_PER_SEC = RATE * FRAME_BYTES  # 192000 bytes/sec
CHUNK_BYTES = 4096       # ~21.3 ms per read/write
SILENCE_CHUNK_MS = 20
SILENCE_BYTES = (RATE * SILENCE_CHUNK_MS // 1000) * FRAME_BYTES  # 3840 bytes
SILENCE_BUF = b"\x00" * SILENCE_BYTES
IDLE_TIMEOUT_SEC = 4.0   # Disconnect CRAS after 4s of silence
SILENCE_GAP_SEC = 0.060  # Only inject silence if PA stops writing for >60ms
F_SETPIPE_SZ = 1031      # Linux fcntl constant to resize pipe buffer

running = True


def _stop(_signum, _frame):
    global running
    running = False


signal.signal(signal.SIGTERM, _stop)
signal.signal(signal.SIGINT, _stop)
signal.signal(signal.SIGPIPE, signal.SIG_IGN)


def try_set_pipe_size(fd, size):
    try:
        fcntl.fcntl(fd, F_SETPIPE_SZ, size)
    except OSError:
        pass


def open_pa_fifo(path):
    # O_RDWR keeps the FIFO open permanently so PulseAudio never gets EPIPE
    while running and not os.path.exists(path):
        time.sleep(0.25)
    if not running:
        return None
    fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
    try_set_pipe_size(fd, 16384)  # ~85 ms buffer
    return fd


def open_cras_fifo(path):
    # Wait briefly for host loop to block on `< "$CRAS_FIFO"`, then open write end
    deadline = time.monotonic() + 3.0
    while running and time.monotonic() < deadline:
        try:
            fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
            try_set_pipe_size(fd, 32768)  # ~170 ms cushion for 2048-frame CRAS/BT blocks
            return fd
        except OSError as e:
            if e.errno in (errno.ENXIO, errno.ENOENT):
                time.sleep(0.02)
                continue
            raise
    return None


def write_all_nonblock(fd, data, timeout=1.0):
    view = memoryview(data)
    written = 0
    deadline = time.monotonic() + timeout
    while written < len(view) and running:
        try:
            n = os.write(fd, view[written:])
            if n == 0:
                return False
            written += n
        except BlockingIOError:
            rem_t = deadline - time.monotonic()
            if rem_t <= 0:
                return False
            select.select([], [fd], [], min(rem_t, 0.02))
        except (BrokenPipeError, OSError):
            return False
    return written == len(view)


def drain_nonblock(fd):
    while True:
        try:
            if not os.read(fd, 65536):
                break
        except (BlockingIOError, OSError):
            break


def main():
    pa_fd = open_pa_fifo(PA_FIFO)
    if pa_fd is None:
        return

    cras_fd = None
    rem = b""
    last_audio_ts = 0.0
    next_silence_ts = 0.0
    last_ino_check = time.monotonic()

    try:
        while running:
            if cras_fd is None:
                # Reopen if PulseAudio ever recreated playback.pcm
                now = time.monotonic()
                if now - last_ino_check >= 2.0:
                    last_ino_check = now
                    try:
                        if os.stat(PA_FIFO).st_ino != os.fstat(pa_fd).st_ino:
                            os.close(pa_fd)
                            pa_fd = open_pa_fifo(PA_FIFO)
                            if pa_fd is None:
                                return
                    except OSError:
                        pass

                # Idle: sleep at ~0% CPU until PulseAudio writes non-silent audio
                r, _, _ = select.select([pa_fd], [], [], 0.5)
                if not r:
                    continue
                try:
                    data = os.read(pa_fd, CHUNK_BYTES)
                except BlockingIOError:
                    continue
                if not data:
                    continue

                buf = rem + data
                aligned = (len(buf) // FRAME_BYTES) * FRAME_BYTES
                chunk, rem = buf[:aligned], buf[aligned:]
                if not chunk:
                    continue
                if not chunk.strip(b"\x00"):
                    time.sleep(len(chunk) / BYTES_PER_SEC)
                    continue

                cras_fd = open_cras_fifo(CRAS_FIFO)
                if cras_fd is None:
                    drain_nonblock(pa_fd)
                    rem = b""
                    continue

                if not write_all_nonblock(cras_fd, chunk, timeout=1.0):
                    os.close(cras_fd)
                    cras_fd = None
                    drain_nonblock(pa_fd)
                    rem = b""
                    continue

                now = time.monotonic()
                last_audio_ts = now
                next_silence_ts = now + SILENCE_GAP_SEC
            else:
                # Active: forward PA audio without ever splicing silence during live playback
                now = time.monotonic()
                if now - last_audio_ts >= IDLE_TIMEOUT_SEC:
                    os.close(cras_fd)
                    cras_fd = None
                    rem = b""
                    continue

                wait_t = max(0.002, min(0.02, next_silence_ts - now))
                r, _, _ = select.select([pa_fd], [], [], wait_t)
                if r:
                    try:
                        data = os.read(pa_fd, CHUNK_BYTES)
                    except BlockingIOError:
                        data = b""
                    if data:
                        buf = rem + data
                        aligned = (len(buf) // FRAME_BYTES) * FRAME_BYTES
                        chunk, rem = buf[:aligned], buf[aligned:]
                        if chunk:
                            if not write_all_nonblock(cras_fd, chunk, timeout=1.0):
                                os.close(cras_fd)
                                cras_fd = None
                                drain_nonblock(pa_fd)
                                rem = b""
                                continue
                            now = time.monotonic()
                            if chunk.strip(b"\x00"):
                                last_audio_ts = now
                            next_silence_ts = now + SILENCE_GAP_SEC
                            continue

                now = time.monotonic()
                if now >= next_silence_ts:
                    if not write_all_nonblock(cras_fd, SILENCE_BUF, timeout=0.5):
                        os.close(cras_fd)
                        cras_fd = None
                        drain_nonblock(pa_fd)
                        rem = b""
                        continue
                    next_silence_ts = time.monotonic() + (SILENCE_CHUNK_MS / 1000.0)
    finally:
        if cras_fd is not None:
            try:
                os.close(cras_fd)
            except OSError:
                pass
        try:
            os.close(pa_fd)
        except OSError:
            pass


if __name__ == "__main__":
    main()

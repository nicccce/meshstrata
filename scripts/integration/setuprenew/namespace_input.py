"""Fixture-only bounded stdin transport across nsenter --join-cgroup.

This does not authorize a target or replace its ownership/namespace checks.
Keep the existing checked command (including its root marker check) intact.
"""
import os
import select
import subprocess
import threading


def run_namespace(prefix, command, payload, *, timeout=60):
    if not isinstance(payload, bytes) or len(payload) > 256 << 10:
        raise ValueError('bounded setup bytes required')
    read_fd, write_fd = os.pipe()
    errors = []
    stop = threading.Event()
    os.set_blocking(write_fd, False)

    def write():
        try:
            view = memoryview(payload)
            while view and not stop.is_set():
                if select.select([], [write_fd], [], 0.1)[1]:
                    view = view[os.write(write_fd, view):]
        except BrokenPipeError:
            pass  # A rejecting child may intentionally close stdin early.
        except OSError as e:
            errors.append(type(e).__name__)
        finally:
            os.close(write_fd)

    # FD number is generated locally; payload never appears in argv/env/files.
    script = 'exec "$@" <&' + str(read_fd) + ' ' + str(read_fd) + '<&-'
    argv = [*prefix, '/bin/sh', '-c', script, '--', *command]
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, pass_fds=(read_fd,), start_new_session=True)
    except BaseException:
        os.close(read_fd)
        os.close(write_fd)
        raise
    os.close(read_fd)
    writer = threading.Thread(target=write, daemon=True)
    writer.start()
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except BaseException:
        proc.kill()
        proc.communicate()
        raise
    finally:
        stop.set()
        writer.join(5)
    if writer.is_alive() or errors:
        raise RuntimeError('namespace input delivery unavailable')
    return subprocess.CompletedProcess(argv, proc.returncode, stdout, stderr)

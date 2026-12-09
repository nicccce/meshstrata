"""Bounded real HTTPS-server error load inside this run's owned net namespace."""
import concurrent.futures
import os
from pathlib import Path
import socket
import time

from preflight import ROOT, sha


def tls_errors(pid, executable_sha256, port, host_net, attempts=1024):
    # Caller selects its own Controller's backend port. Never probe a host or an
    # existing service; both namespace separation and live executable are checked.
    assert os.readlink('/proc/self/ns/net') != host_net
    assert sha(Path('/proc', str(pid), 'exe')) == executable_sha256
    assert 1 <= attempts <= 32768 and 1 <= port <= 65535
    started = time.monotonic()

    def request(_):
        with socket.create_connection(('127.0.0.1', port), timeout=2) as sock:
            sock.settimeout(2)
            # A plain HTTP header to a TLS listener takes the real HTTP server's
            # ordinary TLS error path. No request body, credentials or log replay.
            sock.sendall(b'GET / HTTP/1.0\r\n\r\n')
            try:
                sock.recv(256)
            except (ConnectionResetError, socket.timeout):
                pass

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for first in range(0, attempts, 128):
            assert time.monotonic() - started < 60, 'bounded load deadline exceeded'
            for path, floor in [(ROOT, 16 << 20), (Path('/tmp'), 32 << 20)]:
                value = os.statvfs(path)
                assert value.f_bavail * value.f_frsize >= floor, 'stop before capacity floor'
            list(pool.map(request, range(min(128, attempts - first))))
    return dict(attempted_real_TLS_failures=attempts, seconds=time.monotonic() - started)

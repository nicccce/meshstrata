"""Own SOCKS sessions and short secret-free observation of owned kernel connections."""
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import struct


def receive(sock, length):
    data = bytearray()
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        assert chunk, 'controlled TCP echo closed before expected payload'
        data.extend(chunk)
    return bytes(data)


class Held:
    def __init__(self, client_port, target_port, count):
        self.socket = socket.create_connection(('127.0.0.1', client_port), timeout=5)
        self.socket.settimeout(10)
        self.socket.sendall(b'\x05\x01\x00')
        assert receive(self.socket, 2) == b'\x05\x00'
        self.socket.sendall(b'\x05\x01\x00\x01' + socket.inet_aton('127.0.0.1') + struct.pack('!H', target_port))
        header = receive(self.socket, 4)
        assert header[:2] == b'\x05\x00'
        length = {1: 4, 4: 16}.get(header[3])
        if header[3] == 3:
            length = receive(self.socket, 1)[0]
        assert length is not None
        receive(self.socket, length + 2)
        payload = (b'owned-usage-echo-' * ((count // 17) + 1))[:count]
        self.socket.sendall(payload)
        assert receive(self.socket, count) == payload
        self.count = count

    def close(self):
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.socket.close()


def native_snapshot(state, binary_sha):
    """Reference read OUTSIDE browser idle/sample windows; never return raw connection metadata."""
    state = Path(state)
    records = list(state.rglob('kernel-process.json'))
    assert len(records) == 1
    record = json.loads(records[0].read_text())
    pid = int(record['PID'])
    proc = Path('/proc') / str(pid)
    assert hashlib.sha256((proc / 'exe').read_bytes()).hexdigest() == binary_sha
    assert (proc / 'stat').read_text().rsplit(')', 1)[1].split()[19] == str(record['Start'])
    path = state / 'runtime/api/m.sock'
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(4)
    sock.connect(str(path))
    assert struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0] == pid
    secret = base64.urlsafe_b64encode((state / 'runtime/api.key').read_bytes()).decode().rstrip('=')
    connection = http.client.HTTPConnection('owned-kernel', timeout=4)
    connection.sock = sock
    try:
        connection.request('GET', '/connections', headers={'Authorization': 'Bearer ' + secret})
        response = connection.getresponse()
        assert response.status == 200
        raw = response.read((8 << 20) + 1)
        assert len(raw) <= 8 << 20
        body = json.loads(raw)
    finally:
        connection.close()
    aggregate = {}
    for item in body['connections'] or []:
        name = item['metadata']['inboundName']
        row = aggregate.setdefault(name, dict(connections=0, upload=0, download=0))
        row['connections'] += 1
        for source, target in [('upload', 'upload'), ('download', 'download')]:
            assert isinstance(item[source], int) and item[source] >= 0
            row[target] += item[source]
    return dict(owned_process_sha256=binary_sha, listeners=aggregate)

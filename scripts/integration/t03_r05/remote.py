"""Extra read-only proofs appended to the unchanged T03 worker's dispatch."""
import http.client, struct
base_call = call
PAUSED_PROXIES={}

def call(v):
    if v['op'] == 'proxy-stop':
        matches=[s for s in SERVERS if getattr(s,'kind',None)==v['kind']];assert len(matches)==1
        server=matches[0];PAUSED_PROXIES[v['kind']]=(type(server),server.server_address,server.RequestHandlerClass,{k:getattr(server,k) for k in ('kind','stats','username','password','canary','target_port')})
        return base_call(v)
    if v['op'] == 'proxy-resume':
        cls,address,handler,attrs=PAUSED_PROXIES.pop(v['kind']);server=cls(address,handler)
        for key,value in attrs.items():setattr(server,key,value)
        SERVERS.append(server);threading.Thread(target=server.serve_forever,daemon=True).start();return True
    if v['op'] == 'check-free':
        held=[]
        try:
            for port in v['ports']:
                for kind in (socket.SOCK_STREAM,socket.SOCK_DGRAM):
                    sock=socket.socket(socket.AF_INET,kind);held.append(sock)
                    if kind==socket.SOCK_STREAM:sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                    sock.bind(('0.0.0.0',port))
                    if kind==socket.SOCK_STREAM:sock.listen(1)
            return True
        except OSError:return False
        finally:
            for sock in held:sock.close()
    if v['op'] == 'canary':
        with socket.create_connection(('127.0.0.1', 18080), timeout=3) as s:
            s.sendall(b'GET / HTTP/1.1\r\nHost: controlled.local\r\nConnection: close\r\n\r\n')
            raw = b''
            while b'meshstrata-i03c-controlled-loopback' not in raw:
                part = s.recv(4096)
                if not part: break
                raw += part
            assert b'meshstrata-i03c-controlled-loopback' in raw
        address, port = v['echo'].rsplit(':', 1)
        with socket.create_connection((address, int(port)), timeout=3) as s:
            payload = os.urandom(64); s.sendall(payload); raw = b''
            while len(raw) < len(payload):
                part = s.recv(len(payload)-len(raw)); assert part; raw += part
            assert raw == payload
        return dict(independent_http=True, independent_echo_bytes=64)
    if v['op'] == 'runtime-proof':
        folder = pathlib.Path(v['state']); assert folder.is_relative_to(ROOT)
        rows = []
        for p in folder.rglob('*'):
            if not p.is_file() or p.is_symlink() or p.stat().st_size > 8*1024*1024: continue
            if p.suffix not in ('.json', '.yaml', '.yml'): continue
            raw = p.read_bytes()
            rows.append(dict(path=str(p.relative_to(ROOT)), sha256=hashlib.sha256(raw).hexdigest(),
                             pin_ids={pin: pin.encode() in raw for pin in v['pins']}))
            try:
                config_value=json.loads(raw)
                rows[-1]['ss_declarations']=[dict(name=x.get('name'),type=x.get('type'),port=x.get('port'),udp=x.get('udp','omitted')) for x in config_value.get('listeners',[]) if x.get('type')=='shadowsocks']
            except (ValueError,AttributeError):pass
        active=[]
        for proc in pathlib.Path('/proc').iterdir():
            if not proc.name.isdigit(): continue
            try:
                if os.readlink(proc/'exe')!=str(ROOT/'mihomo'): continue
                argv=(proc/'cmdline').read_bytes().rstrip(b'\0').decode().split('\0')
                if '-f' not in argv: continue
                config=pathlib.Path(argv[argv.index('-f')+1])
                if not config.is_relative_to(folder): continue
                raw=config.read_bytes(); value=json.loads(raw)
                sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);sock.settimeout(3)
                sock.connect(str(folder/'runtime/api/m.sock'))
                peer_pid=struct.unpack('3i',sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[0]
                assert peer_pid==int(proc.name)
                connection=http.client.HTTPConnection('mihomo',timeout=3);connection.sock=sock
                connection.request('GET','/proxies',headers={'Authorization':'Bearer '+value['secret']})
                response=connection.getresponse();body=response.read(1024*1024+1);assert response.status==200 and len(body)<=1024*1024
                live=json.loads(body);connection.close()
                fd_inodes={}
                for fd in (proc/'fd').iterdir():
                    with contextlib.suppress(OSError):
                        target=os.readlink(fd)
                        if target.startswith('socket:['):fd_inodes[fd.name]=target[8:-1]
                active.append(dict(socket_fd_inodes=fd_inodes,api_peer_pid=peer_pid,live_egress_names=sorted(name for name in live['proxies'] if name.startswith('egress_')),pid=int(proc.name), start=(proc/'stat').read_text().split()[21],
                                   path=str(config.relative_to(ROOT)),sha256=hashlib.sha256(raw).hexdigest(),
                                   egress_names=[p['name'] for p in value.get('proxies',[]) if p.get('name','').startswith('egress_')],
                                   listener_names=[p['name'] for p in value.get('listeners',[])]))
            except (OSError,ValueError,KeyError): continue
        return dict(files=rows,active=active,owned_socket_snapshot=base_call(dict(op='snapshot')))
    return base_call(v)

import base64,contextlib,http.server,json,socket,socketserver,ssl,threading,time,urllib.parse
from dnswire import question,reply
class Recorder:
 def __init__(self,path):self.path=path;self.items=[];self.lock=threading.Lock()
 def add(self,kind,**kw):
  with self.lock:
   v=dict(time=time.time(),kind=kind,**kw);self.items.append(v)
   with self.path.open('a')as f:f.write(json.dumps(v)+'\n')
class Zone:
 def __init__(self,tag,record):self.tag=tag;self.record=record;self.proxy='proxy-'+tag+'.proxy.core.test';self.doh='doh-'+tag+'.resolver.core.test';self.fail_names=set()
 def answer(self,role,data,peer,transport):
  _,name,typ,_,_=question(data);ip=None;rcode=0
  if name in self.fail_names:rcode=2
  elif role in('bootstrap','proxy-doh'):
   if name==self.proxy:ip='10.86.10.20'
   elif name==self.doh:ip='10.86.10.55'
   else:rcode=3
  elif name.endswith('.business.core.test'):ip='10.86.10.80'
  else:rcode=3
  self.record.add('dns',resolver=role,transport=transport,qname=name,qtype=typ,rcode=rcode,answer=ip,peer=peer[0]);return reply(data,ip,rcode)
class UDP(socketserver.ThreadingUDPServer):allow_reuse_address=True;daemon_threads=True
class TCP(socketserver.ThreadingTCPServer):allow_reuse_address=True;daemon_threads=True
class UDPQuery(socketserver.BaseRequestHandler):
 def handle(self):
  data,sock=self.request
  with contextlib.suppress(Exception):sock.sendto(self.server.zone.answer(self.server.role,data,self.client_address,'udp'),self.client_address)
class TCPQuery(socketserver.BaseRequestHandler):
 def handle(self):
  self.request.settimeout(5)
  with contextlib.suppress(Exception):
   size=int.from_bytes(self.request.recv(2),'big');data=b''
   while len(data)<size:data+=self.request.recv(size-len(data))
   result=self.server.zone.answer(self.server.role,data,self.client_address,'tcp');self.request.sendall(len(result).to_bytes(2,'big')+result)
class HTTPS(http.server.ThreadingHTTPServer):
 daemon_threads=True;allow_reuse_address=True
 def get_request(self):
  s,peer=self.socket.accept();s.settimeout(8);self.record.add('tls_accept',role=self.role,peer=peer[0],cert_mode=self.cert_mode)
  try:return self.contexts[self.cert_mode].wrap_socket(s,server_side=True),peer
  except Exception:
   s.close();self.record.add('tls_handshake_failed',role=self.role,peer=peer[0],cert_mode=self.cert_mode);raise
class DoH(http.server.BaseHTTPRequestHandler):
 protocol_version='HTTP/1.1'
 def do_GET(self):
  query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query);raw=query.get('dns',[''])[0];data=base64.urlsafe_b64decode(raw+'='*((-len(raw))%4));self.respond(data)
 def do_POST(self):self.respond(self.rfile.read(int(self.headers.get('Content-Length','0'))))
 def respond(self,data):
  try:body=self.server.zone.answer(self.server.role,data,self.client_address,'https')
  except Exception:self.send_error(400);return
  self.send_response(200);self.send_header('Content-Type','application/dns-message');self.send_header('Content-Length',str(len(body)));self.send_header('Connection','close');self.end_headers();self.wfile.write(body);self.close_connection=True
 def log_message(self,*_):pass
class Origin(http.server.BaseHTTPRequestHandler):
 protocol_version='HTTP/1.1'
 def do_GET(self):
  host=self.headers.get('Host','').split(':')[0];self.server.record.add('https_origin',host=host,peer=self.client_address[0]);body=('meshstrata-coredns:'+self.server.zone.tag+':'+host).encode();self.send_response(200);self.send_header('Content-Length',str(len(body)));self.send_header('Connection','close');self.end_headers();self.wfile.write(body);self.close_connection=True
 def log_message(self,*_):pass
class UDPEcho(socketserver.BaseRequestHandler):
 def handle(self):
  data,sock=self.request;self.server.record.add('udp_origin',peer=self.client_address[0],size=len(data));sock.sendto(b'controlled-udp:'+data,self.client_address)
def start(zone,contexts,record):
 servers=[]
 for role,ip in [('bootstrap','10.86.10.53'),('exit-dns','10.86.10.56'),('ingress-dns','10.86.10.57')]:
  for cls,handler in[(UDP,UDPQuery),(TCP,TCPQuery)]:
   s=cls((ip,53),handler);s.zone=zone;s.role=role;servers.append(s)
 for role,ip,handler in [('proxy-doh','10.86.10.54',DoH),('business-doh','10.86.10.55',DoH),('origin','10.86.10.80',Origin)]:
  s=HTTPS((ip,443),handler);s.zone=zone;s.role=role;s.contexts=contexts;s.cert_mode='good';s.record=record;servers.append(s)
 s=UDP(('10.86.10.80',9000),UDPEcho);s.record=record;servers.append(s)
 for s in servers:threading.Thread(target=s.serve_forever,daemon=True).start()
 return servers

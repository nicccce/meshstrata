#!/usr/bin/env python3
"""Application DNS + HTTPS using the resolution result, no hosts/IP override."""
import argparse,json,os,socket,ssl,sys,time
from pathlib import Path
sys.dont_write_bytecode=True
from dnswire import query,answers
p=argparse.ArgumentParser();p.add_argument('name');p.add_argument('--ca',required=True);p.add_argument('--tag',required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--udp',action='store_true');p.add_argument('--dns-only',action='store_true');p.add_argument('--qtype',type=int,default=1);a=p.parse_args();start=time.monotonic();result={'name':a.name,'status':'fail'}
try:
 ident=int.from_bytes(os.urandom(2),'big');data=query(a.name,typ=a.qtype,ident=ident)
 with socket.socket(socket.AF_INET,socket.SOCK_DGRAM)as s:s.settimeout(20);s.sendto(data,('10.86.10.53',53));raw,peer=s.recvfrom(65535)
 dns=answers(raw);assert dns['id']==ident;result['dns']=dns;assert dns['rcode']==0,'DNS lookup refused'
 if a.dns_only:
  assert a.qtype!=16 or dns['texts']==['controlled-dns:'+a.name];result['status']='dns_expected_response'
 elif a.udp:
  assert dns['addresses'];ip=dns['addresses'][0]
  with socket.socket(socket.AF_INET,socket.SOCK_DGRAM)as s:
   s.settimeout(4);s.sendto(('dns-udp-'+a.tag).encode(),(ip,9000))
   try:s.recvfrom(4096);result['status']='udp_forwarded'
   except(socket.timeout,ConnectionRefusedError):result['status']='udp_no_response'
 else:
  assert dns['addresses'];ip=dns['addresses'][0]
  context=ssl.create_default_context(cafile=a.ca)
  with socket.create_connection((ip,443),timeout=12)as conn:
   with context.wrap_socket(conn,server_hostname=a.name)as tls:
    tls.sendall(('GET / HTTP/1.1\r\nHost: '+a.name+'\r\nConnection: close\r\n\r\n').encode());body=b''
    while chunk:=tls.recv(8192):body+=chunk
  assert ('meshstrata-coredns:'+a.tag+':'+a.name).encode()in body;result.update(status='https_expected_response',certificate_verified=True,hostname_verified=True)
except Exception as exc:result.update(error_type=type(exc).__name__,error_message=str(exc)[:180])
result['seconds']=round(time.monotonic()-start,3);a.output.write_text(json.dumps(result,indent=2));a.output.chmod(0o600);print(json.dumps({k:result[k]for k in('status','error_type')if k in result}));sys.exit(0 if result['status']in('https_expected_response','udp_no_response','dns_expected_response')else 1)

"""Small nonrecursive controlled-zone DNS fixture, UDP/TCP/DoH wire format."""
import socket,struct

def name_at(data,offset):
 labels=[];end=None;seen=set()
 while True:
  if offset in seen or offset>=len(data):raise ValueError('invalid DNS name')
  seen.add(offset);n=data[offset]
  if n&0xc0==0xc0:
   if offset+1>=len(data):raise ValueError('truncated pointer')
   if end is None:end=offset+2
   offset=((n&0x3f)<<8)|data[offset+1];continue
  if n&0xc0:raise ValueError('unsupported label')
  offset+=1
  if not n:return '.'.join(labels).lower(),end or offset
  if n>63 or offset+n>len(data):raise ValueError('invalid label')
  labels.append(data[offset:offset+n].decode('ascii'));offset+=n

def question(data):
 if len(data)<12:raise ValueError('short query')
 ident,flags,qd,_,_,_=struct.unpack('!6H',data[:12]);assert qd==1
 name,end=name_at(data,12);typ,cls=struct.unpack('!HH',data[end:end+4]);assert cls==1
 return ident,name,typ,data[12:end+4],flags

def query(name,typ=1,ident=1234):
 wire=b''.join(bytes([len(p)])+p.encode('ascii')for p in name.rstrip('.').split('.'))+b'\0'
 return struct.pack('!6H',ident,0x0100,1,0,0,0)+wire+struct.pack('!HH',typ,1)

def reply(data,address=None,rcode=0,ttl=120):
 ident,name,typ,q,flags=question(data);answer=b''
 if not rcode and address and typ==1:answer=b'\xc0\x0c'+struct.pack('!HHIH',1,1,ttl,4)+socket.inet_aton(address)
 if not rcode and address and typ==16:
  value=('controlled-dns:'+name).encode();rdata=bytes([len(value)])+value;answer=b'\xc0\x0c'+struct.pack('!HHIH',16,1,ttl,len(rdata))+rdata
 return struct.pack('!6H',ident,0x8080|(flags&0x0100)|rcode,1,int(bool(answer)),0,0)+q+answer

def answers(data):
 ident,flags,qd,an,_,_=struct.unpack('!6H',data[:12]);off=12
 for _ in range(qd):_,off=name_at(data,off);off+=4
 ips=[];texts=[]
 for _ in range(an):
  _,off=name_at(data,off);typ,cls,ttl,n=struct.unpack('!HHIH',data[off:off+10]);off+=10
  if typ==1 and cls==1 and n==4:ips.append(socket.inet_ntoa(data[off:off+n]))
  if typ==16 and n>0:texts.append(data[off+1:off+1+data[off]].decode())
  off+=n
 return dict(id=ident,rcode=flags&15,addresses=ips,texts=texts)

#!/usr/bin/env python3
"""Only bounded probes to the two authorized hosts and actual case ports."""
import argparse,json,os,pathlib,sys,traceback
from preflight import IPS,write
from run import Worker
p=argparse.ArgumentParser();p.add_argument('private_root');p.add_argument('--layout',choices=['original','five-slot','sharing'],required=True);p.add_argument('--extra',action='store_true');a=p.parse_args()
a.layout=a.layout if a.extra else 'original'
os.umask(0o077);root=pathlib.Path(a.private_root);mapping=json.loads((root/'mapping.json').read_text());folder=root/'network';folder.mkdir(mode=0o700)
if json.loads((root/'case-plan.json').read_text()).get('scenario')=='sharing':a.layout='sharing'
regular=[['tcp',x] for x in [8443,9443,38443]+(list(range(28443,28446)) if a.layout in ('original','sharing') else list(range(28443,28448)))]+[['udp',28446]]
extra=([['tcp',x] for x in range(29443 if a.layout in ('original','sharing') else 29444,29446 if a.layout in ('original','sharing') else 29446)]+[['udp',29443]]) if a.extra else []
if a.layout=='sharing':extra=[x for x in extra if x[0]=='tcp']  # extra node declares SS TCP only
workers=[];rows=[];result=dict(layout=a.layout,extra=a.extra,result='blocked')
try:
 for i in range(2):
  w=Worker(i,folder,mapping['remote']);workers.append(w);w.call('probe-start',ports=regular+(extra if i==0 else []),allowed=IPS)
 for i,w in enumerate(workers):
  for target,label in [(i,'loopback'),(1-i,'peer')]:
   value=w.call('probe',host='127.0.0.1' if label=='loopback' else IPS[target],ports=regular+(extra if target==0 else []));rows.append(dict(source='AB'[i],destination=label,probes=value))
 # Include Ubuntu public self path for the extra layout only.
 if extra:rows.append(dict(source='A',destination='self-public',probes=workers[0].call('probe',host=IPS[0],ports=extra)))
 result['result']='pass' if all(x['pass_'] for row in rows for x in row['probes']) else 'blocked'
finally:
 for w in workers:
  try:result.setdefault('cleanup',{})['AB'[w.index]]=w.call('finish');w.close()
  except Exception:write(folder/('cleanup-error-'+str(w.index)+'.txt'),traceback.format_exc());result['result']='blocked'
 result['rows']=rows;write(root/'network.json',result)
 print(json.dumps(dict(result=result['result'],probes=sum(len(r['probes']) for r in rows),failed=[dict(source=r['source'],destination=r['destination'],transport=x['transport'],port=x['port'],error=x['error']) for r in rows for x in r['probes'] if not x['pass_']])),flush=True)
if result['result']!='pass':sys.exit(1)

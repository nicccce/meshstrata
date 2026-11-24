#!/usr/bin/env python3
"""Finite offline checks for safety-critical test-helper behavior only."""
import ast,contextlib,io,json,pathlib,tempfile
import importlib.util
spec=importlib.util.spec_from_file_location("r05_selfcheck_run",pathlib.Path(__file__).with_name("run.py"));run=importlib.util.module_from_spec(spec);spec.loader.exec_module(run)
from preflight import COMMIT,ROOT
here=pathlib.Path(__file__).parent
for path in here.glob('*.py'):ast.parse(path.read_text(),filename=str(path))
source=(ROOT/'scripts/integration/t03/worker.py').read_text();prefix,loop=source.rsplit('try:\n for line in sys.stdin:',1)
ast.parse(prefix+(here/'remote.py').read_text()+'\ntry:\n for line in sys.stdin:'+loop)
class HTTP:
 def __init__(self,revoked):self.revoked=revoked;self.calls=[]
 def api(self,method,path,data=None):
  self.calls.append((method,path,data))
  if method=='DELETE':self.revoked=True
  return dict(id='sub_fixture',revision=3,revoked_at='fixture' if self.revoked else None,operations=[dict(cleanup='confirmed')])
with tempfile.TemporaryDirectory(dir='/tmp',prefix='t03-r05-selfcheck-') as tmp:
 for revoked in (False,True):
  value=object.__new__(run.base.Run);value.http=HTTP(revoked);value.root=pathlib.Path(tmp);value.downloads={'sub_fixture':'private-fixture'};value.fetch=lambda *a:None;value.record=lambda *a:None
  value.cleanup_subscription(dict(id='sub_fixture'));calls=[c for c in value.http.calls if c[0]=='DELETE']
  assert (not calls if revoked else len(calls)==2 and calls[0][2] is calls[1][2])
print(json.dumps(dict(product_commit=COMMIT,ast_files=len(list(here.glob('*.py'))),remote_composed_ast=True,revoked_get_only=True,own_delete_exact_replay=True,network=False,productExecuted=False)))
# Strict status validation remains after private response capture, with no retry.
import types,email.message
class Response:
 def __init__(self,code):self.code=code;self.calls=0
 def raw(self,*args,**kwargs):
  self.calls+=1;return json.dumps(dict(error=dict(code='DEPENDENCY_IN_USE'))).encode(),email.message.Message(),self.code
with tempfile.TemporaryDirectory(dir='/tmp',prefix='t03-r05-trace-selfcheck-') as tmp:
 for code,allowed in ((409,False),(404,False),(409,True)):
  folder=pathlib.Path(tmp)/('%s-%s'%(code,allowed));folder.mkdir(mode=0o700)
  holder=types.SimpleNamespace(root=folder,request_starts=[],passwords=[],trace=[]);inner=Response(code);trace=run.Trace(inner,holder)
  rejected=False
  try:trace.api('DELETE','/api/v1/routes/route_fixture',dict(expected_revision=1),status=(409,) if allowed else (200,202))
  except AssertionError:rejected=True
  assert rejected is not allowed and inner.calls==1
  assert holder.trace[-1]['status']==code and (folder/'http-private-responses/000001.json').exists()
print(json.dumps(dict(strictUnexpected404And409=True,explicit409Accepted=True,responseCapturedBeforeRejection=True,retries=0,network=False)))

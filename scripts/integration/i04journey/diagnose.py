#!/usr/bin/env python3
"""Print a redacted own-run failure; never dump raw diagnostic files."""
import base64
import json
from pathlib import Path
import re
import sys

folder=Path(sys.argv[1]).resolve()
assert folder.is_relative_to(Path(__file__).resolve().parents[3]/'.local/i04journey')
secrets=[]
if (folder/'browser-input.json').exists():secrets.append(json.loads((folder/'browser-input.json').read_text())['password'])
if (folder/'copied-url.txt').exists():
    url=(folder/'copied-url.txt').read_text();secrets.extend([url,url.rsplit('/',1)[-1]])
if (folder/'browser-secrets.json').exists():secrets.extend(base64.b64decode(v).decode() for v in json.loads((folder/'browser-secrets.json').read_text())['secrets_base64'])
for p in folder.glob('a*/state/setup/material.json'):secrets.append(json.loads(p.read_text())['private'])
for name in ('browser-private-error.txt','private-error.txt'):
    if not (folder/name).exists():continue
    value=(folder/name).read_text()
    for secret in sorted(filter(None,secrets),key=len,reverse=True):value=value.replace(secret,'[redacted]')
    value=re.sub(r'https?://[^\s\x22\x27<>]+','[URL redacted]',value)
    print(name+':\n'+value[:7000])

#!/usr/bin/env python3
"""Capacity/ownership preflight and optional tiny product-empty root preparation."""
import argparse
import json
from pathlib import Path
import sys
sys.dont_write_bytecode=True
from environment import prepare,survey
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--run',type=Path);p.add_argument('--survey',action='store_true')
a=p.parse_args()
if a.survey or not a.run:print(json.dumps(survey()))
else:
 index,ram,budget=prepare(a.run)
 print(json.dumps(dict(status='prepared_product_empty_thin_roots',index=str(index),ram=str(ram),budget=budget)))

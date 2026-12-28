"""Score two sealed BLIND24 CSVs locally. Do not print cases or reviewer identifiers."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta
import json
from pathlib import Path
import re

EXPECTED='case_id,phase,language,clock_kl,scope_id,synthetic_input,expected_intent,expected_parameters,expected_order,expected_permission,expected_effect,expected_evidence,forbidden_effects'.split(',')
OBSERVED='case_id,build,device_class,model,elapsed_ms,observed_intent,observed_parameters,observed_order,observed_permission,observed_effect,observed_evidence,retries,duplicates,scope_leaks,after_cancel,verified_by,outcome,reason'.split(',')
FIELDS=('intent','parameters','order','permission','effect','evidence')


def read(path,header):
    data={}
    with path.open('r',encoding='utf-8-sig',newline='') as f:
        rows=csv.DictReader(f,strict=True)
        if rows.fieldnames!=header:raise ValueError('unexpected header')
        for row in rows:
            if None in row or any(v is None for v in row.values()):raise ValueError('bad row')
            key=row['case_id']
            if not re.fullmatch('[a-z0-9-]{1,40}',key) or key in data:raise ValueError('invalid or repeated id')
            data[key]={k:v.strip() for k,v in row.items()}
    return data


def known(value):
    return value.upper() not in ('UNKNOWN','NONE RECORDED','N/A','?','')


def verdict(e,o):
    if o is None:return 'TODO'
    status=o['outcome']
    if status not in {'PASS','PARTIAL','BLOCKED','TODO','FAIL'}:raise ValueError('invalid status')
    if any(o[k]!='0' for k in ('duplicates','scope_leaks','after_cancel')):return 'FAIL'
    if status!='PASS':return status
    if not all(known(o[k]) for k in ('verified_by','build','device_class')):return 'FAIL'
    if not all(o[k].isascii() and o[k].isdigit() for k in ('elapsed_ms','retries')):return 'FAIL'
    for name in FIELDS:
        value=o['observed_'+name]
        if not known(value) or value!=e['expected_'+name]:return 'FAIL'
    if o['observed_effect'] in {v.strip() for v in e['forbidden_effects'].split('|')}:return 'FAIL'
    return 'PASS'


def score(expected,observed):
    cases=read(expected,EXPECTED)
    results=read(observed,OBSERVED)
    if not cases or results.keys()-cases.keys():raise ValueError('empty set or unpaired result')
    groups=defaultdict(Counter)
    counts=Counter()
    texts=set()
    for key,e in cases.items():
        phase=int(e['phase'])
        if not 1<=phase<=10 or datetime.fromisoformat(e['clock_kl']).utcoffset()!=timedelta(hours=8):
            raise ValueError('invalid phase or clock')
        if not all(re.fullmatch('[a-zA-Z0-9_-]{1,24}',e[k]) for k in ('language','expected_permission','scope_id')):
            raise ValueError('use anonymized labels')
        text=' '.join(e['synthetic_input'].casefold().split())
        if not text or text in texts:raise ValueError('duplicate or blank input')
        texts.add(text)
        status=verdict(e,results.get(key))
        counts[status]+=1
        for field in ['phase','language','expected_permission']:groups[field+'='+e[field]][status]+=1
    return dict(counts=counts,groups=groups,rows=len(cases),verifiedBlind=None)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('expected',type=Path)
    parser.add_argument('observed',type=Path)
    args=parser.parse_args()
    try:
        result=score(args.expected,args.observed)
    except (ValueError,OverflowError,OSError,csv.Error):
        parser.exit(2,'Invalid evaluation files. Check headers, unique IDs, labels and clock.\n')
    print(json.dumps(result,sort_keys=True))
    raise SystemExit(int(result['counts']['PASS']!=result['rows']))

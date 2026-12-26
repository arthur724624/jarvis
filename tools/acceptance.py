"""Independent oracles for bounded schedule constraints and role/project visibility.
Variants are not counted as independent user instructions or as a blind test.
"""
from itertools import product, combinations
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import sys,sqlite3,tempfile,random,os
for key in list(os.environ):
    if key.startswith(('JARVIS_', 'ANTHROPIC_', 'OLLAMA_', 'GOOGLE_ROUTES_')):
        os.environ.pop(key)
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import missions, semantic, server

def schedules():
    # Each subject must occupy one allowed slot without overlapping another.
    subjects=['design','logic','networks','systems','studio']
    # Enumerate canonical sets of allowed weekdays per subject, independently of order.
    choices=[tuple(d for d in range(1,6) if mask & (1<<(d-1))) for mask in range(1,32)]
    patterns=list(combinations(choices[::2][:12],4))+list(combinations(choices[:10]+choices[18:22],5))
    random.Random(2017184683).shuffle(patterns)
    feasible=0
    for i,sets in enumerate(patterns[:1024]):
        rows=[dict(title=name,day=d,start='09:00',end='10:00',place='class')
              for name,days in zip(subjects,sets) for d in days]
        expected=any(len(set(p))==len(p) for p in product(*sets))
        try:
            picked=missions.solve(rows)
        except missions.Invalid:
            assert not expected,i
        else:
            assert expected and len(picked)==len(sets)==len({r['day'] for r in picked}),i
            assert {r['title'] for r in picked}==set(subjects[:len(sets)]) and all(r in rows for r in picked)
            feasible+=1
    print('Scheduling variants: 1024/1024; feasible',feasible,'infeasible',1024-feasible)


def recall():
    hits=leaks=cases=0
    with tempfile.TemporaryDirectory() as folder,patch.object(server,'DB',Path(folder)/'fixture.db'), \
            patch('local_ai.status',return_value='offline'):
        with closing(sqlite3.connect(server.DB)): pass
        server.setup()
        topics=['tomato','capacitor','coffee','education','journal','terminal','machine','bicycle']
        projects=['station','studio','archive']
        roles=['jarvis','friday']
        server.modify(dict(op='add',items=[dict(kind='memory',title=f'{word} {p} {role}',category='project',owner=role,project=p)
                                           for word,p,role in product(topics,projects,roles)]))
        for word,p,role in product(topics,projects,roles):
            cases+=1
            refs=semantic.search(server.connect,'memory',word,3,role,p)['refs']
            hits+=any(r['body']==f'{word} {p} {role}' for r in refs)
            leaks+=sum(r['location']!=role or r['title']!=p for r in refs)
        print('Exact lexical recall@3',hits,'/',cases,'out of scope',leaks)
        assert hits==cases and not leaks

if __name__=='__main__':
    schedules()
    recall()

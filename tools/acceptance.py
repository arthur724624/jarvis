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
        concepts=[('学费','tuition','yuran'),('截止','deadline','tarikh akhir'),('通勤','commute','perjalanan'),
                  ('教室','classroom','bilik kuliah'),('作业','assignment','tugasan'),('考试','exam','peperiksaan')]
        hits=leaks=cases=0
        for lang in range(3):
            project='learn'+str(lang)
            server.modify(dict(op='add',items=[dict(kind='memory',title=group[lang],category='project',owner=role,
                               project=project) for group,role in product(concepts,roles)]))
            for group,role in product(concepts,roles):
                for query in group:
                    if query==group[lang]:continue
                    cases+=1
                    refs=semantic.search(server.connect,'memory',query,3,role,project)['refs']
                    hits+=any(r['body']==group[lang] for r in refs)
                    leaks+=sum(r['location']!=role or r['title']!=project for r in refs)
        print('Cross-language lexical recall@3',hits,'/',cases,'out of scope',leaks)
        assert hits==cases and not leaks

def deadlines():
    """Independent minute-grid oracle. Parameter variation, not user scenarios."""
    import availability, math
    rng=random.Random(2017184683)
    impossible=0
    for _ in range(1000):
        rows=[]
        busy=set()
        finish=rng.randrange(30,240)
        length=rng.randrange(1,100)
        for i in range(rng.randrange(9)):
            due=rng.randrange(1,300)
            effort=rng.choice([0,0,17,34,61])
            progress=rng.randrange(101)
            travel=rng.choice([0,8])
            buffer=rng.choice([0,5])
            done=rng.randrange(5)==0
            rows.append(dict(kind='task',done=done,due=60*due,effort=effort,progress=progress,travel=travel,buffer=buffer))
            used=math.ceil(effort*(100-progress)/100)+travel+buffer
            if not done:
                busy.update(range(due-used,due) if used else [due])
        expected=next((x for x in range(finish-length,0,-1) if busy.isdisjoint(range(x,x+length))),None)
        try:
            actual=availability.latest(rows,0,finish*60,length)
        except ValueError:
            assert expected is None
            impossible+=1
        else:
            assert expected is not None and actual==(expected*60,(expected+length)*60)
    print('Deadline grid variants 1000, infeasible',impossible)

if __name__=='__main__':
    deadlines()
    schedules()
    recall()

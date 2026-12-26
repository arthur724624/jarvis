"""Fresh local cases. No tool dispatch, no model calls, no data from the personal DB."""
from datetime import datetime,timedelta
from itertools import product
from pathlib import Path
import argparse
import random
import secrets
import missions
import planner
import reasoning

# Fixed before scoring. Compare only with the published routing corpora.
PROMPTS=[
 ('P','Can you check RAM pressure for this study session?'),
 ('P','麻烦看一眼目前磁盘占用了多少'),
 ('P','Semak penggunaan CPU sekarang, boleh?'),
 ('A','Please launch Calculator for my physics tutorial.'),
 ('A','调出画图让我画一张电路图'),
 ('A','Buka Chrome untuk kelas tutorial.'),
 ('R','Remind me in 37 minutes to stretch my legs.'),
 ('R','再过四十三分钟叫我检查仪器'),
 ('R','Ingatkan saya dalam 17 minit untuk ambil buku.'),
 ('PA','看一下内存，再打开记事本写实验报告'),
 ('AP','Open Notepad, then check CPU usage for me.'),
 ('B','请不要为了查资料而打开浏览器'),
 ('B','Do not launch PowerPoint before my presentation.'),
 ('B','Jangan buka Chrome untuk tugasan ini.'),
 ('B','今天先别打开计算器，我想自己算'),
 ('B','不要帮我设提醒，我已经写在纸上'),
 ('Q','帮我打开上回那个'),
 ('Q','Open the one I used yesterday'),
 ('Q','打开那个软件吧'),
 ('N','“帮我打开记事本”这句话怎么用英语表达？'),
 ('N','The textbook says “launch Chrome” on page 23.'),
 ('N','帮我把「明天提醒我写周报」翻译成马来文'),
 ('N','What is the difference between TCP and UDP?'),
 ('N','我想了解牛顿第二定律的历史'),
]


def evaluate(seed,rounds=120):
    rng=random.Random(seed)
    old={line.split('\t')[-1] for book in ('routing_200.tsv','routing_extra.tsv')
         for line in Path(__file__).with_name(book).read_text(encoding='utf8').splitlines()}
    prompts=[(c,q) for c,q in PROMPTS if q not in old]
    misses=[(c,planner.screen(q)['code'],q) for c,q in prompts if planner.screen(q)['code']!=c]
    print('Routing (expected, actual):',len(prompts)-len(misses),'/',len(prompts),misses)
    solved=times=impossible=0
    for _ in range(rounds):
        groups=[]
        for course in range(rng.randint(2,6)):
            choices=[]
            for i in range(rng.randint(1,3)):
                day=rng.randint(1,2)
                h=rng.randint(8,12)
                choices.append(dict(title=str(course),day=day,start=f'{h:02}:00',end=f'{h+rng.randint(1,2):02}:00',place='Lab'))
            groups.append(choices)
        def valid(selection):
            slots=[(c['day'],h) for c in selection for h in range(int(c['start'][:2]),int(c['end'][:2]))]
            return len(slots)==len(set(slots))
        feasible=any(valid(p) for p in product(*groups))
        impossible+=int(not feasible)
        try:
            result=missions.solve(sum(groups,[]))
            solved+=int(feasible and valid(result) and len(result)==len(groups) and all(sum(r in g for r in result)==1 for g in groups))
        except missions.Invalid as exc:
            solved+=int(not feasible and '无解' in str(exc))
        durations=[rng.randint(1,120) for i in range(3)]
        deadline=datetime(2026,8,2)+timedelta(minutes=rng.randrange(1440))
        expected=deadline-timedelta(minutes=sum(durations))
        question='依次'+ '、'.join(f'{stage}{n}分钟' for stage,n in zip(('车程','停车','步行'),durations))+f'，截止{deadline:%H:%M}，最晚几点出发'
        res=reasoning.solve(question)
        times+=int(bool(res and res[1].startswith('最迟 '+('前一天 ' if expected.day==1 else '')+expected.strftime('%H:%M')+' 出发')))
    print('Seed',seed,'schedule',solved,'/',rounds,'infeasible',impossible,'timeline',times,'/',rounds)
    return not misses and solved==times==rounds


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--seed',type=int)
    args=parser.parse_args()
    raise SystemExit(0 if evaluate(args.seed if args.seed is not None else secrets.randbits(32)) else 1)

"""Bounded local agents. Only named read operations and a fixed offline app template."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import time

ROOT=Path(__file__).resolve().parent
DAYS='一二三四五六日'
EXAMPLE='''程序设计|周一|09:00-10:30|B101
数据库|周一|10:00-11:00|C201
数据库|周二|10:00-11:00|C201
离散数学|周三|14:00-15:30|D102'''
STEPS={'courses':'JARVIS · 解析课程与备选时段','candidate':'JARVIS · 生成初排',
       'solution':'FRIDAY · 检查冲突，必要时回溯重排','build':'JARVIS · 生成离线课表应用',
       'verify':'FRIDAY · 检查数据、脚本语法与交付文件'}
RESEARCH={'wiki':'检索 Wikipedia 摘要','crossref':'检索 Crossref 出版记录','papers':'阅读 Europe PMC 论文摘要',
          'intro':'阅读首篇百科导言','record':'逐篇回查相关 DOI 的标题与出版年（最多四篇）','compare':'比对来源与关键词'}
class Paused(Exception): pass
class Invalid(ValueError): pass


def steps(keys,goal,deps=None):
    if not isinstance(keys,(list,tuple)) or any(not isinstance(k,str) for k in keys) or (deps is not None and not isinstance(deps,dict)):
        raise Invalid('计划或依赖格式错误。')
    if not isinstance(goal,str) or not goal.strip() or not 1<=len(keys)<=12 or len(set(keys))!=len(keys):
        raise Invalid('计划为空、重复或超过 12 步。')
    ordered={}
    for key in keys:
        parents=(deps or {}).get(key,[])
        if key not in ('calendar','schedule','health','security','memory','knowledge','summary','recheck') or \
                not isinstance(parents,list) or any(not isinstance(p,str) or p not in ordered for p in parents) or len(set(parents))!=len(parents):
            raise Invalid('未知工具或循环、缺失的依赖。')
        ordered[key]=dict(tool=key,depends=parents,risk='read',goal=goal[:120],input=digest(goal),
                          expected='本机证据' if key!='summary' else '建议',timeout=600,
                          attempts=0,state='pending',evidence='')
    return ordered


def checkpoint(job,key,label,fn,save,ttl=None):
    def stop():
        if job['status']=='cancelled' or job.get('pause'):
            raise Paused()
    stop()
    data=job.setdefault('checks',{})
    cached=data.get(key)
    spec=job.get('graph',{}).get(key,{})
    parents=[(p,data.get(p,{}).get('scope'),data.get(p,{}).get('value')) for p in spec.get('depends',[])]
    inputs=[job.get(k) for k in ('text','source','project','share','role','projectVersion')]
    scope=digest(json.dumps([inputs,spec.get('input'),spec.get('risk'),parents],sort_keys=True))
    compatible=cached and (cached.get('scope')==scope or ('scope' not in cached and job.get('kind')!='workflow'))
    if compatible and (ttl is None or 0<=time.time()-cached['at']<ttl):
        return cached['value']
    # Invalidate before recollection. A failed refresh cannot certify its descendants.
    invalid={key}
    for child,child_spec in job.get('graph',{}).items():
        if invalid.intersection(child_spec['depends']):
            invalid.add(child)
    for stale in invalid:
        data.pop(stale,None)
    job['phase']=label
    started=time.monotonic()
    result=fn()
    if time.monotonic()-started>=job.get('graph',{}).get(key,{}).get('timeout',600):
        raise Invalid('本步骤超时，已丢弃迟到结果。')
    if job['status']=='cancelled':
        raise Paused()
    data[key]=dict(value=result,at=int(time.time()),scope=scope)
    job['log']=[*job['log'],label+' ✓'][-32:]
    save(job)
    stop()
    return result


def timetable(text):
    return bool(re.search(r'课表|时间表系统|timetable',text,re.I))


def parse(source):
    if not isinstance(source,str) or len(source)>4000:
        raise Invalid('课程输入过长。')
    rows=[]
    for line in source.strip().splitlines():
        if not line.strip():
            continue
        parts=[p.strip() for p in line.split('|')]
        if len(parts)!=4:
            raise Invalid('每行应包含课程、星期、起止时间、地点四栏。')
        title,day,period,place=parts
        match=re.fullmatch(r'(周|星期)?([一二三四五六日天1-7])',day)
        if not match or not title or len(title)>60 or len(place)>60 or len(rows)>=50:
            raise Invalid('请检查课程名称、星期和地点。最多 50 行。')
        day=match[2].replace('天','日')
        d=int(day) if day.isdigit() else DAYS.index(day)+1
        times=period.split('-')
        if len(times)!=2 or not all(re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',v) for v in times) or times[0]>=times[1]:
            raise Invalid('时段应为同一天内递增的 HH:MM-HH:MM。')
        rows.append(dict(title=title,day=d,start=times[0],end=times[1],place=place))
    if not rows:
        raise Invalid('请填写课程或加载示例。')
    return rows


def consistent(rows,selection):
    if sorted(r['title'] for r in selection)!=sorted(set(r['title'] for r in rows)):
        return False
    if any(r not in rows for r in selection):
        return False
    ordered=sorted(selection,key=lambda r:(r['day'],r['start']))
    return all(a['day']!=b['day'] or a['end']<=b['start'] for a,b in zip(ordered,ordered[1:]))


def solve(rows):
    groups={}
    for row in rows:
        groups.setdefault(row['title'],[]).append(row)
    # Fewest choices first. The final conflict check uses a separate sorted sweep.
    order=sorted(groups.values(),key=len)
    budget=25000
    selected=[]
    def visit(i):
        nonlocal budget
        if i==len(order):
            return True
        for row in order[i]:
            budget-=1
            if budget<0:
                raise Invalid('组合超过 25000 次，请缩小备选范围。')
            if any(row['day']==v['day'] and row['start']<v['end'] and row['end']>v['start'] for v in selected):
                continue
            selected.append(row)
            if visit(i+1):
                return True
            selected.pop()
        return False
    if not visit(0):
        raise Invalid('必选课程存在重叠，当前无解。请为冲突课程补充同名备选时段。')
    if not consistent(rows,selected):
        raise Invalid('独立核对未通过。')
    return sorted(selected,key=lambda r:(r['day'],r['start']))


def generate(selection):
    raw=json.dumps(selection,ensure_ascii=True,separators=(',',':')).replace('<',r'\u003c')
    template=(ROOT/'timetable.html').read_text(encoding='utf8')
    if template.count('/*COURSES*/[]')!=1:
        raise Invalid('课表模板不完整。')
    return template.replace('/*COURSES*/[]',raw)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def verify(html,rows,selection):
    if not consistent(rows,selection) or html!=generate(selection):
        raise Invalid('课程或应用内容未通过复核。')
    script=html.split('<script>',1)[1].split('</script>',1)[0]
    node=shutil.which('node')
    if not node:
        raise Invalid('需要 Node.js 才能运行语法验证。')
    result=subprocess.run([node,'--check','-'],input=script.encode(),timeout=12,capture_output=True,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode:
        raise Invalid('脚本语法检查失败。')
    return digest(html)


def build(job,save):
    def step(key,fn):
        return checkpoint(job,key,STEPS[key],fn,save)
    rows=step('courses',lambda:parse(job['source']))
    initial=step('candidate',lambda:list({r['title']:r for r in reversed(rows)}.values()))
    if job.pop('reviewFirst',False):
        description='初排无重叠，可继续生成。' if consistent(rows,initial) else '初排有冲突，恢复后将自动寻找备选时段。'
        job['preview']=description+'\n'+'\n'.join(f"周{DAYS[r['day']-1]} {r['start']}–{r['end']}  {r['title']}" for r in initial)
        raise Paused()
    job.pop('preview',None)
    def repair():
        if consistent(rows,initial):
            return sorted(initial,key=lambda r:(r['day'],r['start']))
        job['log']=[*job['log'],'初排重叠 · 切换到备选时段搜索']
        return solve(rows)
    selected=step('solution',repair)
    html=generate(selected)
    step('build',lambda:digest(html))
    # A changed template requires a fresh syntax check before any download.
    if job['checks']['build']['value']!=digest(html):
        job['checks'].pop('verify',None)
        job['checks'].pop('build')
        step('build',lambda:digest(html))
    step('verify',lambda:verify(html,rows,selected))
    lines=[f"周{DAYS[r['day']-1]} {r['start']}–{r['end']}  {r['title']} · {r['place']}" for r in selected]
    return (f'已生成本机离线课表 · {len(selected)} 门课程。已核对每门只选一次、时间无重叠和脚本语法。\n'
            +('使用了示例数据，请替换为个人课表。\n' if job['source']==EXAMPLE else '')+'\n'.join(lines))


def artifact(job):
    if job.get('kind')!='timetable' or job['status']!='done':
        raise Invalid('当前没有可下载的已验证课表。')
    html=generate(job['checks']['solution']['value'])
    if digest(html)!=job['checks']['verify']['value']:
        raise Invalid('模板已更新，请重新生成并验证。')
    return html


def lesson(job):
    if job['status'] not in ('done','failed','partial'):
        return ''
    name={'workflow':'分步检查','team':'联合复核','research':'公开资料检索','timetable':'课程排程',
          'analysis':'分析','schedule':'日程','health':'设备检查','builder':'应用开发'}[job['kind']]
    if job['status']=='partial':
        return f"待复测 · {name}有 {len(job.get('missing',[]))} 项缺失。核实缺项后再从有效检查点继续。"
    if job['status']=='failed':
        reason='时段无解，请增设备选。' if job['kind']=='timetable' and '无解' in job['result'] else '请核对输入与前置条件。'
        return f"待复测 · {name}未完成。{reason} 请先查明已执行步骤，避免重复操作。"
    if job['kind']=='timetable':
        method='每门课选一个时段。初排重叠时优先安排备选少的科目，逐一回溯，按日排序复核后再生成。'
    elif job['kind']=='research':
        method='按原始链接和 DOI 去重，复查相关书目，再对照百科摘要。关键词重合仍需阅读原文。'
    elif job.get('review') in ('分歧','待核实'):
        method='两份独立意见没有达成一致，先验证原始数据，再作决定。'
    else:
        method='根据已完成步骤逐项检查输出，复测后再采纳。'
    return ('经验 · '+name+'。'+method)[:240]

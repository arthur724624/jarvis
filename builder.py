"""Local specification -> offline web app -> real browser checks -> bounded revision."""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
import local_ai
import missions as m
import webapp

STEPS=['从需求设计字段、数据类型和汇总方式','生成独立网页应用','在临时目录测试新增、搜索、编辑、持久化、删除和两种屏宽','根据失败反馈修改设计并复测，最多三版']
TYPES=['text','number','date','checkbox','select']
FIELD=dict(type='object',properties=dict(label={'type':'string'},kind={'type':'string','enum':TYPES},
           choices={'type':'string'}),required=['label','kind','choices'])
SCHEMA=dict(type='object',properties=dict(title={'type':'string'},fields={'type':'array','items':FIELD,'minItems':2,'maxItems':9}),
            required=['title','fields'])


def spec(raw,required):
    if not isinstance(raw,dict) or not isinstance(raw.get('fields'),list):
        raise m.Invalid('需要包含 fields 的设计。')
    def name(s):
        if not isinstance(s,str) or not 1<=len(s.strip())<=32 or re.search(r'[\x00-\x1f<>]',s):
            raise m.Invalid('名称需为 1 至 32 个普通字符。')
        return s.strip()
    fields=[]
    for item in raw['fields']:
        if not isinstance(item,dict) or item.get('kind') not in TYPES:
            raise m.Invalid('字段类型无效。')
        choices=[]
        if item['kind']=='select':
            if not isinstance(item.get('choices'),str):
                raise m.Invalid('选项必须是逗号分隔的字符串。')
            choices=list(dict.fromkeys(name(c) for c in re.split('[,，]',item['choices'])))
            if not 2<=len(choices)<=12:
                raise m.Invalid('选择字段需要 2 到 12 个不同选项。')
        fields.append(dict(label=name(item.get('label')),kind=item['kind'],choices=choices))
    labels={f['label'] for f in fields}
    if len(fields)!=len(labels) or not 2<=len(fields)<=9:
        raise m.Invalid('需要 2 到 9 个名称不同的字段。')
    missing=[s for s in required if s not in labels]
    if missing:
        raise m.Invalid('缺少必需字段 '+', '.join(missing))
    if not any(f['kind']=='text' for f in fields):
        raise m.Invalid('至少需要一个可搜索的 text 字段。')
    return dict(title=name(raw.get('title')),fields=fields)


def render(plan):
    template=(m.ROOT/'record_app.html').read_text(encoding='utf8')
    if template.count('/*PLAN*/null')!=1:
        raise m.Invalid('应用模板缺失。')
    return template.replace('/*PLAN*/null',json.dumps(plan,ensure_ascii=True).replace('<',r'\u003c'))


def check(html,target=None):
    node=shutil.which('node')
    if not node or not (m.ROOT/'tools/project/node_modules/playwright-core').is_dir():
        raise m.Invalid('需要 Node.js 和 tools/project 依赖，请先运行 npm ci --prefix tools/project。')
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/'app.html'
        path.write_bytes(html.encode())
        try:
            proc=subprocess.run([node,str(m.ROOT/'tools/check_app.mjs'),str(path)],cwd=folder,timeout=50,
                input=json.dumps(target).encode(),
                capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except subprocess.TimeoutExpired:
            raise m.Invalid('浏览器测试超时。') from None
    if proc.returncode or b'PASS' not in proc.stdout:
        code=proc.stdout.decode(errors='ignore').strip()
        if code not in ('create','reload','edit','search','delete','layout','total','script','empty','button','output'):
            raise m.Invalid('无法运行浏览器验收，请检查 Chrome 或 Edge 及 Playwright。')
        raise m.Invalid('浏览器检查未通过 '+code)
    return m.digest(html)


def run(job,save):
    if job.get('interactive'):
        return webapp.run(job,save,check)
    required=job['fields']
    error=''
    for n in range(1,4):
        def design():
            prompt=('设计用户所需的单页离线记录管理应用，仅返回 JSON。title 是简短应用名，fields 为 2 到 9 个字段，'
                    '每个包含 label、kind 和 choices。至少一个 text。金额、分数等用 number，日期用 date，'
                    '完成状态用 checkbox，分类用 select，choices 为逗号分隔的 2-12 个选项，其余用空串。'
                    '不要写代码。必须原样包含字段 '+json.dumps(required,ensure_ascii=False)+'。需求：'+job['text'][:600]+
                    '\n上一版验收反馈：'+(error or '首次设计'))
            if n>1:
                prompt+='\n上一版设计：'+json.dumps(job['checks']['design'+str(n-1)]['value']['plan'],ensure_ascii=False)[:780]
            try:
                raw,model=local_ai.structured(prompt,SCHEMA)
            except ValueError as exc:
                raise m.Invalid(str(exc)) from exc
            return dict(plan=raw,model=model)
        draft=m.checkpoint(job,'design'+str(n),'设计第 '+str(n)+' 版',design,save)
        try:
            plan=spec(draft['plan'],required)
            html=render(plan)
            key='test'+str(n)
            if job['checks'].get(key,{}).get('value')!=m.digest(html):
                job['checks'].pop(key,None)
            m.checkpoint(job,key,'运行浏览器验收',lambda:check(html),save)
        except m.Invalid as exc:
            error=str(exc)
            job.setdefault('revisions',{})[str(n)]=dict(passed=False,reason=error[:160])
            save(job)
            if n==3 or error.startswith(('需要 Node','无法运行','浏览器测试超时')):
                raise
            job['log']=[*job['log'],error+' · 返回设计步骤']
            continue
        job.setdefault('revisions',{})[str(n)]=dict(passed=True,digest=m.digest(html))
        job.update(version=n)
        return (plan['title']+' · '+draft['model']+' · 第 '+str(n)+' 版\n字段：'+
                '、'.join(f['label'] for f in plan['fields'])+
                '\n浏览器已验证增删改查、刷新保留及手机和桌面宽度。请自行核对业务需求。')


def artifact(job):
    if job.get('status')!='done':
        raise m.Invalid('尚未完成验收。')
    if job.get('interactive'):
        return webapp.artifact(job)
    n=str(job['version'])
    html=render(spec(job['checks']['design'+n]['value']['plan'],job['fields']))
    if job['checks']['test'+n]['value']!=m.digest(html):
        raise m.Invalid('应用已变化，请重新生成并测试。')
    return html

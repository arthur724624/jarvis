"""Create an isolated, self-contained interactive front end with a user-owned acceptance check."""
from html import escape
from html.parser import HTMLParser
import json
import re
import local_ai
import missions as m

SCHEMA=dict(type='object',properties={k:dict(type='string') for k in ('html','css','js')},required=['html','css','js'])
TAGS=set('main section article aside header footer div h1 h2 h3 h4 p strong em span b i br label input button textarea ul li ol select option output small table thead tbody tr td th progress hr details summary'.split())
ATTRS=set('id class min max value placeholder step for type checked disabled selected rows title aria-label aria-live maxlength readonly role name lang'.split())


class Fragment(HTMLParser):
    def handle_starttag(self,tag,attrs):
        if tag not in TAGS or any(k not in ATTRS for k,v in attrs):
            raise m.Invalid('HTML 只允许基础控件与常用属性。请移除 style 和 onclick 属性，改用 CSS 与事件监听。')
        if tag=='input' and dict(attrs).get('type','text') not in ('text','number','range','checkbox','date','time','radio','button'):
            raise m.Invalid('请使用基本输入类型。')

    def handle_endtag(self,tag):
        if tag not in TAGS:
            raise m.Invalid('结束标签无效。')


def render(raw):
    if not isinstance(raw,dict) or any(not isinstance(raw.get(k),str) for k in SCHEMA['required']):
        raise m.Invalid('请提供 html、css 和 js 三段源代码。')
    html,css,js=[raw[k].strip() for k in SCHEMA['required']]
    # Small local models sometimes wrap a snippet or add a load handler.
    for tag in ('style','script'):
        part=css if tag=='style' else js
        match=re.fullmatch(rf'<{tag}>\s*(.*?)\s*</{tag}>',part,re.I|re.S)
        if match:
            if tag=='style':
                css=match[1]
            else:
                js=match[1]
    js=re.sub(r"^\s*window\.addEventListener\(\s*['\x22](?:load|DOMContentLoaded)['\x22]\s*,",
              "document.addEventListener('DOMContentLoaded',",js)
    js=re.sub(r'^\s*window\.onload\s*=', 'document.body.onload=',js)
    js=re.sub(r'\.innerHTML\s*=(?!=)', '.textContent=',js)
    if not html or len(html+css+js)>20000 or re.search(r'@(?!media\b|keyframes\b)|url\s*\(|[<\\]',css,re.I):
        raise m.Invalid('请只写本地 CSS 规则，不要导入、网址或样式标签。')
    parser=Fragment()
    parser.feed(html)
    parser.close()
    blocked=re.search(r'(?i:</?script)|\\u[0-9a-f]{4}|\b(?:fetch|location|open|parent|top|window|globalThis|XMLHttpRequest|navigator|WebSocket|RTCPeerConnection|cookie|localStorage|eval|Function|import|constructor|prototype|innerHTML|outerHTML|insertAdjacentHTML|setAttribute|Worker)\b',js)
    if blocked:
        raise m.Invalid('请移除受限写法 '+blocked[0]+'，改用 DOM 事件和 textContent。')
    policy="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    doc=('<!doctype html><meta charset=utf-8><meta http-equiv="Content-Security-Policy" content="'+policy+'">'
         '<style>*{box-sizing:border-box}body{font:16px/1.5 system-ui;margin:0;padding:20px;background:#f4f7fa;color:#152f42;overflow-wrap:anywhere}'
         'main{max-width:720px;margin:0 auto}button,input,select,textarea{font:inherit;max-width:100%;padding:10px;border-radius:8px}'
         'button{cursor:pointer;background:#084a64;color:white;border:0}'+css+
         '\nbody{margin:0!important;max-width:100%!important}body *{box-sizing:border-box;min-width:0;max-width:100%}'
         '@media(max-width:600px){body{padding:14px!important}body :is(div,section,main){flex-wrap:wrap}}'
         '</style>'+html+
         '<script>"use strict";\n'+js+'\n</script>')
    return ('<!doctype html><html lang="zh"><meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; frame-src \'self\'; style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
            '<title>JARVIS · Local App</title><style>body{margin:0}iframe{display:block;border:none;width:100%;height:100dvh}</style>'
            '<iframe title="本机应用" sandbox="allow-scripts" srcdoc="'+escape(doc,quote=True)+'"></iframe></html>')


def run(job,save,check):
    target=job['accept']
    error=''
    previous=''
    for attempt in range(1,4):
        n=str(attempt)
        prompt=('编写单页小程序。使用用户的语言，三个 JSON 字段合计不超过 400 个 token。'
                'html 只放 main 内的片段，使用 h1、p、div、button、label、input 和 id 属性，不写 onclick、style 或 script 标签。'
                'css 最多三条规则，基础排版和按钮样式已提供。js 是页面末尾执行的原生 JS，显式定义变量，'
                '用 document.getElementById 和 addEventListener 绑定，更新 textContent。不用 window、存储、链接、网络或第三方库。'
                '\n需求：'+job['text']+
                ('\n按钮文字必须完全等于「'+target[0]+'」，点击一次后，在单独的 p 元素只显示「'+target[1]+'」，不要其他前后缀。' if target else '')+
                '\n上一版错误：'+error+'\n上版代码：'+previous[:2200])
        def design():
            try:
                code,model=local_ai.structured(prompt,SCHEMA,1450)
                return dict(code=code,model=model)
            except ValueError:
                return dict(code={},model='unknown')
        draft=m.checkpoint(job,'code'+n,'编写交互网页 · 第 '+n+' 版',design,save)
        try:
            html=render(draft['code'])
            key='webtest'+n
            if job['checks'].get(key,{}).get('value')!=m.digest(html):
                job['checks'].pop(key,None)
            m.checkpoint(job,key,'检查脚本、布局与指定交互',lambda:check(html,target),save)
        except m.Invalid as exc:
            error=str(exc)
            job.setdefault('revisions',{})[n]=dict(passed=False,reason=error[:160])
            save(job)
            if attempt==3 or error.startswith(('需要 Node','无法运行','浏览器测试超时')):
                raise
            previous=json.dumps(draft['code'],ensure_ascii=False)
            job['log']=[*job['log'],error+' · 返回编码步骤']
            continue
        job.setdefault('revisions',{})[n]=dict(passed=True,digest=m.digest(html))
        job.update(version=attempt)
        return (draft['model']+' · 第 '+n+' 版 · 已验证页面非空、无脚本报错、390 和 1366 像素宽度无横向溢出。'+
                ('\n已验证点击「'+target[0]+'」显示「'+target[1]+'」。' if target else '\n未指定点击验收，其他交互需自行核对。'))


def artifact(job):
    n=str(job['version'])
    html=render(job['checks']['code'+n]['value']['code'])
    if m.digest(html)!=job['checks']['webtest'+n]['value']:
        raise m.Invalid('模板已更新，需要重新生成。')
    return html

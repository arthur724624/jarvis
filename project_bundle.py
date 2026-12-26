"""Expand an accepted records app into a fixed, testable offline Python project."""
import base64
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

TEMPLATES=Path(__file__).resolve().parent/'templates'
CLIENT="""
let version=null,pending=false;
async function sync(action,data){
 if(pending||action==='save'&&version===null)return;
 pending=true;
 const controls=Array.from(document.querySelectorAll('button,input,select'));
 controls.forEach(e=>e.disabled=true);
 try{
   const response=await fetch('/records',{method:'POST',headers:{'Content-Type':'application/json','X-Records':'1'},
     body:JSON.stringify({action,version,rows:data})});
   if(!response.ok)throw Error();
   const state=await response.json();
   if(!valid(state.rows))throw Error();
   version=state.version;rows=state.rows;
   $('msg').textContent='本机数据库 · 第 '+version+' 版';
   $('editor').hidden=true;$('filter').value='';show();
 }catch{
   $('msg').textContent='读取失败、格式有误或版本已变化。请检查本机服务，备份后刷新核对。';
 }finally{pending=false;controls.forEach(e=>e.disabled=false)}
}
function commit(data){
 if(!valid(data))return $('msg').textContent='请检查输入格式，最多保留 2000 项。';
 return sync('save',data);
}
"""


def bundle(html,plan):
    start=html.index('\nfunction commit(data)')
    end=html.index("\n$('new').onclick",start)
    html=html[:start]+CLIENT+html[end:]
    html=html[:html.index('\ntry{const saved=')]+"\nsync('load');\n</script></body></html>"
    html=html.replace("default-src 'none';","default-src 'none'; connect-src 'self';",1)
    html=html.replace('记录仅存于当前浏览器。更换浏览器、移动文件或清理数据前请先备份。','本机 SQLite 保留最近两版。数据和备份请妥善保存。')
    files={'index.html':html,'schema.json':json.dumps(plan,ensure_ascii=False,indent=2),
           'app.py':(TEMPLATES/'records_backend.py').read_text(encoding='utf8'),
           'check.py':(TEMPLATES/'records_check.py').read_text(encoding='utf8'),
           '.gitignore':'records.db*\n__pycache__/\n*.json.bak\n',
           'README.md':'# 本机记录应用\n\n使用 Python 3.10 或更高版本。解压后运行 python check.py，再运行 python app.py，打开 http://127.0.0.1:8788/ 。\n\n只供本机单人使用。数据库明文保存，保留上一个版本。用页面的 JSON 备份和导入恢复数据。不要把数据库或个人备份提交到 Git。\n'}
    files['README.md']+="""
## 本机接口与数据模型

POST /records 只接受同源 JSON 和 X-Records 请求头值 1。
传 {"action":"load"} 读取 version 和 rows。保存时传 action 为 save、刚读到的 version 和完整 rows。
每行是按 schema.json 字段顺序排列的数组。409 表示输入或版本冲突，请保留本地修改并重新读取。

SQLite 单表 state 的 version 是整数主键，data 是全量行的 JSON 文本。
最近两版位于同一个数据库，不能代替独立备份。部署前在空目录解包运行 check.py。
"""
    # Only fixed code runs. Generated names and choices stay in JSON.
    with tempfile.TemporaryDirectory() as folder:
        for name in ('schema.json','app.py','check.py'):
            (Path(folder)/name).write_text(files[name],encoding='utf8')
        try:
            subprocess.run([sys.executable,'-B','-E','-s','check.py'],cwd=folder,check=True,capture_output=True,timeout=15)
        except (OSError,subprocess.SubprocessError) as exc:
            raise ValueError('项目数据库验收失败，未打包。') from exc
    data=io.BytesIO()
    with zipfile.ZipFile(data,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for key,value in files.items():
            z.writestr(key,value)
    return dict(zip=base64.b64encode(data.getvalue()).decode())

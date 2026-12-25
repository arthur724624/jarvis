"""Text extraction and local keyword retrieval for user-selected material."""
import base64
from contextlib import closing
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET
from zipfile import ZipFile


def setup(db):
    db.execute('''CREATE TABLE IF NOT EXISTS sources (
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
        digest TEXT UNIQUE NOT NULL, pieces INTEGER NOT NULL)''')
    db.execute('''CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(
        source UNINDEXED, location UNINDEXED, body UNINDEXED, tokens)''')


def tokens(text):
    words = re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+', unicodedata.normalize('NFKC',text).lower())
    for word in words:
        if word.isascii():
            if word not in {'the','a','of','is','to','in','with','how','and','for','this','what','on','it','my','from','are'}:
                yield word[:48]
        else:
            for i in range(len(word)-1):
                token=word[i:i+2]
                if token not in {'根据','资料','我的','什么','请问','知识','识库','多少','文件','如何','中的'}:
                    yield token


def sections(raw, ext):
    if ext=='.pdf':
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(raw))
        if reader.is_encrypted or len(reader.pages)>200:
            raise ValueError('请使用未加密且不超过 200 页的 PDF。')
        for i,page in enumerate(reader.pages,1):
            yield f'第 {i} 页',page.extract_text() or ''
    elif ext in {'.docx','.pptx'}:
        with ZipFile(io.BytesIO(raw)) as doc:
            files=['word/document.xml'] if ext=='.docx' else sorted(
                (n for n in doc.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml', n)),
                key=lambda n:int(re.search(r'\d+',n)[0]))
            if sum(doc.getinfo(n).file_size for n in files)>20000000 or len(files)>300:
                raise ValueError('Office 文档解压后过大。')
            for path in files:
                xml=doc.read(path)
                if b'<!DOCTYPE' in xml.upper() or b'<!ENTITY' in xml.upper():
                    raise ValueError('不支持含自定义 XML 实体的文件。')
                root=ET.fromstring(xml)
                paragraphs=[''.join(t.text or '' for t in p.iter() if t.tag.endswith('}t'))
                            for p in root.iter() if p.tag.endswith('}p')]
                place='正文' if ext=='.docx' else '幻灯片 '+re.search(r'\d+',path)[0]
                yield place,'\n'.join(paragraphs)
    elif ext in {'.txt','.md','.csv','.json','.py','.js','.css','.html','.log'}:
        yield '正文',raw.decode('utf-8-sig')
    else:
        raise ValueError('格式不支持，请选 PDF、DOCX、PPTX 或 UTF-8 文本。')


def extract(raw, ext):
    if not raw or len(raw)>5242880:
        raise ValueError('文件必须非空且不超过 5 MB。')
    if ext=='.pdf' and __name__!='__main__':
        try:
            p=subprocess.run([sys.executable,'-B',str(Path(__file__).resolve())], input=raw,
                             capture_output=True,timeout=25,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except subprocess.TimeoutExpired:
            raise ValueError('提取 PDF 超时，请拆分文件。') from None
        if p.returncode:
            raise ValueError('PDF 无可读取文字、加密、损坏或超出限制。扫描件请使用截图。')
        return json.loads(p.stdout)
    result=[]
    total=0
    try:
        for place,content in sections(raw,ext):
            content=re.sub(r'\s+',' ',content).strip()
            total+=len(content)
            if total>350000:
                raise ValueError('文字超过 35 万字，请拆分文件。')
            for offset in range(0,len(content),380):
                if offset and len(content)-offset<=60:
                    break
                result.append((place+' · 段 '+str(offset//380+1),content[offset:offset+440]))
    except UnicodeError:
        raise ValueError('请先将文件另存为 UTF-8。') from None
    except ValueError:
        raise
    except Exception:
        raise ValueError('文档读取失败，请检查文件格式。') from None
    if not result:
        raise ValueError('没有可提取的文字，请检查文件。')
    return result


def manage(connect,data):
    with closing(connect()) as db, db:
        op=data.get('op','list')
        if op=='add':
            title=Path(data['name']).name.strip()
            if not title or len(title)>220:
                raise ValueError('文件名无效。')
            raw=base64.b64decode(data['data'],validate=True)
            digest=hashlib.sha256(raw).hexdigest()
            if db.execute('SELECT id FROM sources WHERE digest=?',(digest,)).fetchone():
                raise ValueError('这份资料已在知识库中。')
            chunks=extract(raw,Path(title).suffix.lower())
            sid=db.execute('INSERT INTO sources(title,digest,pieces) VALUES(?,?,?)',
                           (title,digest,len(chunks))).lastrowid
            db.executemany('INSERT INTO passages(source,location,body,tokens) VALUES(?,?,?,?)',
                           [(sid,place,body,' '.join(tokens(title+' '+body))) for place,body in chunks])
        elif op=='delete':
            sid=int(data['id'])
            db.execute("""DELETE FROM vectors WHERE kind='passage'
                          AND item IN (SELECT rowid FROM passages WHERE source=?)""",(sid,))
            db.execute('DELETE FROM passages WHERE source=?',(sid,))
            db.execute('DELETE FROM sources WHERE id=?',(sid,))
        elif op!='list':
            raise ValueError('未知知识库操作。')
        return [dict(r) for r in db.execute('SELECT id,title,pieces FROM sources ORDER BY id DESC')]


def retrieve(connect,question,source=None):
    words=list(dict.fromkeys(tokens(question)))[:48]
    if not words:
        return []
    query=' OR '.join('"'+word+'"' for word in words)
    sql='''SELECT title,location,body FROM passages JOIN sources ON sources.id=passages.source
           WHERE passages MATCH ?'''
    args=[query]
    if source:
        sql+=' AND sources.id=?'
        args.append(int(source))
    with closing(connect()) as db:
        return [dict(row) for row in db.execute(sql+' ORDER BY rank LIMIT 3',args)]


if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent/'.local-ai'/'libs'))
    sys.stdout.buffer.write(json.dumps(extract(sys.stdin.buffer.read(),'.pdf'),ensure_ascii=False).encode())


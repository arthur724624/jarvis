"""Single-user localhost server. Run python app.py from the extracted project."""
from contextlib import closing
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3

ROOT=Path(__file__).resolve().parent
DB=ROOT/'records.db'


def validate(fields,rows):
    if type(rows)!=list or len(rows)>2000:
        raise ValueError
    for row in rows:
        if type(row)!=list or len(row)!=len(fields):
            raise ValueError
        for value,f in zip(row,fields):
            kind=f['kind']
            if kind=='checkbox':
                if type(value)!=bool:
                    raise ValueError
                continue
            if not isinstance(value,str) or not value.strip() or len(value)>250:
                raise ValueError
            if kind=='number' and not abs(float(value))<=1e12:
                raise ValueError
            if kind=='date' and date.fromisoformat(value).isoformat()!=value:
                raise ValueError
            if kind=='select' and value not in f['choices']:
                raise ValueError


def records(path,fields,update=None):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS state(version INTEGER PRIMARY KEY, data TEXT NOT NULL)')
        version,data=db.execute('SELECT version,data FROM state ORDER BY version DESC LIMIT 1').fetchone() or (0,'[]')
        if update is not None:
            if not isinstance(update,dict) or type(update.get('version'))!=int or update['version']!=version:
                raise ValueError('版本过期')
            validate(fields,update.get('rows'))
            data=json.dumps(update['rows'],ensure_ascii=False)
            version+=1
            db.execute('INSERT INTO state VALUES(?,?)',(version,data))
            db.execute('DELETE FROM state WHERE version<?',(version-1,))
        return dict(version=version,rows=json.loads(data))


class Handler(BaseHTTPRequestHandler):
    def send(self,status,body,mime='application/json'):
        self.send_response(status)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path!='/' or self.headers.get('Host')!=self.server.host:
            return self.send(404,b'{}')
        self.send(200,(ROOT/'index.html').read_bytes(),'text/html')

    def do_POST(self):
        if (self.path!='/records' or self.headers.get('Host')!=self.server.host
            or self.headers.get('Origin')!='http://'+self.server.host or self.headers.get('X-Records')!='1'
            or self.headers.get_content_type()!='application/json'):
            return self.send(403,b'{}')
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=6000000:
                raise ValueError
            op=json.loads(self.rfile.read(n))
            if type(op)!=dict or op.get('action') not in ('load','save'):
                raise ValueError
            result=records(DB,self.server.fields,op if op['action']=='save' else None)
            self.send(200,json.dumps(result).encode())
        except (ValueError,RecursionError,sqlite3.Error):
            self.send(409,b'{}')


def serve(port=8788):
    srv=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    srv.host='127.0.0.1:'+str(srv.server_port)
    srv.fields=json.loads((ROOT/'schema.json').read_text(encoding='utf8'))['fields']
    return srv


if __name__=='__main__':
    with serve() as srv:
        print('http://'+srv.host+'/')
        srv.serve_forever()

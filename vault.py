"""Windows per-user DPAPI snapshots of the entire SQLite database."""
from contextlib import closing, contextmanager
import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
import sqlite3
import tempfile
import threading

HEADER=b'JARVIS-DPAPI-1\n'
SUPPORTED=os.name=='nt' and hasattr(sqlite3.Connection,'serialize')
_lock=threading.Lock()


class Blob(ct.Structure):
    _fields_=[('size',wt.DWORD),('data',ct.c_void_p)]


def _dpapi(data,protect):
    if not SUPPORTED:
        raise ValueError('加密数据库需要 Windows 和支持 SQLite 序列化的 Python 3.11+。')
    crypto=ct.WinDLL('crypt32',use_last_error=True)
    call=crypto.CryptProtectData if protect else crypto.CryptUnprotectData
    call.argtypes=[ct.POINTER(Blob),ct.c_void_p,ct.c_void_p,ct.c_void_p,ct.c_void_p,wt.DWORD,ct.POINTER(Blob)]
    call.restype=wt.BOOL
    buf=ct.create_string_buffer(data)
    src=Blob(len(data),ct.addressof(buf))
    dest=Blob()
    if not call(ct.byref(src),None,None,None,None,1,ct.byref(dest)):
        raise ValueError('Windows 无法处理加密数据。请检查当前账号，原数据库已保留。')
    try:
        return ct.string_at(dest.data,dest.size)
    finally:
        ct.memset(dest.data,0,dest.size)
        ct.windll.kernel32.LocalFree(ct.c_void_p(dest.data))


@contextmanager
def _exclusive(path):
    # Serialize each read/modify/replace, including across different --port instances.
    with _lock:
        if os.name!='nt':
            yield
            return
        import msvcrt
        with open(str(path)+'.lock','a+b') as f:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_LOCK,1)
            try:
                yield
            finally:
                msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)


def status(path):
    encrypted=False
    if path.exists() and path.stat().st_size:
        with path.open('rb') as f:
            header=f.read(16)
        encrypted=header.startswith(HEADER)
        if not encrypted and header!=b'SQLite format 3\x00':
            raise ValueError('数据库格式无法识别，已停止写入。')
    return dict(encrypted=encrypted,supported=SUPPORTED)


def _save(path,raw,backup=False):
    encoded=HEADER+_dpapi(raw,True)
    with tempfile.NamedTemporaryFile(prefix=path.name+'.',dir=path.parent,delete=False) as out:
        tmp=Path(out.name)
    try:
        with tmp.open('wb') as out:
            out.write(encoded)
            out.flush()
            os.fsync(out.fileno())
        saved=tmp.read_bytes()
        if saved!=encoded or _dpapi(saved[len(HEADER):],False)!=raw:
            raise ValueError('加密数据校验失败，原文件已保留。')
        if backup:
            copy=Path(str(path)+'.pre-encryption.dpapi')
            if not copy.exists():
                # Publish only the verified, flushed file. A full disk cannot
                # leave a truncated file at the permanent recovery path.
                with tempfile.TemporaryDirectory(dir=path.parent) as folder:
                    candidate=Path(folder)/'backup'
                    with candidate.open('xb') as f:
                        f.write(saved)
                        f.flush()
                        os.fsync(f.fileno())
                    if candidate.read_bytes()!=saved:
                        raise ValueError('备份校验失败，未替换原文件。')
                    if os.name=='nt':
                        os.rename(candidate,copy)  # Windows refuses an existing target.
                    else:
                        os.link(candidate,copy)
            previous=copy.read_bytes()
            if not previous.startswith(HEADER) or _dpapi(previous[len(HEADER):],False)!=raw:
                raise ValueError('已有备份与当前数据不同，请先另外保管旧备份。原数据库已保留。')
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def quarantine(db):
    """Review restored material on the new copy before allowing retrieval."""
    import json
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'entries' not in tables:raise ValueError('缺少任务表，未恢复。')
    if 'inactive' not in {r[1] for r in db.execute('PRAGMA table_info(entries)')}:
        db.execute('ALTER TABLE entries ADD COLUMN inactive INTEGER DEFAULT 0')
    db.execute("UPDATE entries SET inactive=1 WHERE kind='memory'")
    if 'vectors' in tables:db.execute("DELETE FROM vectors WHERE kind='memory'")
    if 'agent_jobs' in tables:
        for key,value in db.execute('SELECT id,payload FROM agent_jobs').fetchall():
            job=json.loads(value)
            if job.get('share') or job.get('memoryVersion'):
                job.update(status='paused',result='',phase='',checks={},missing=[],pause=False)
                for k in ('sources','memoryVersion','lesson','verdict','reviewScope'):job.pop(k,None)
                db.execute('UPDATE agent_jobs SET payload=? WHERE id=?',(json.dumps(job),key))


def snapshot_copy(source,target,*,restore_review=False):
    """Copy a stopped DB to a new DPAPI file. Never restore in-place."""
    if not SUPPORTED or not source.is_file():
        raise ValueError('需要已有数据库和同一 Windows 账户。')
    with _exclusive(source):
        if any(Path(str(source)+s).exists() for s in ('-wal','-journal','-shm')):
            raise ValueError('数据库仍有日志，请先停服并检查。')
        data=source.read_bytes()
        raw=_dpapi(data[len(HEADER):],False) if data.startswith(HEADER) else data
        if not raw.startswith(b'SQLite format 3\x00'):
            raise ValueError('源数据格式异常。')
        with closing(sqlite3.connect(':memory:')) as check:
            check.deserialize(raw)
            check.execute('PRAGMA trusted_schema=OFF')
            check.execute('PRAGMA query_only=ON')
            if check.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
                raise ValueError('备份校验失败。')
            if restore_review:
                check.execute('PRAGMA query_only=OFF')
                with check:quarantine(check)
                if check.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise ValueError('恢复校验失败。')
                raw=check.serialize()
        with tempfile.TemporaryDirectory(dir=target.parent) as temp:
            verified=Path(temp)/'verified'
            _save(verified,raw)
            os.link(verified,target)


def migrate(path):
    with _exclusive(path):
        if status(path)['encrypted']:
            return status(path)
        if not SUPPORTED or not path.is_file():
            raise ValueError('需要 Windows 和支持 SQLite 序列化的 Python 3.11+。')
        if any(Path(str(path)+suffix).exists() for suffix in ('-wal','-shm','-journal')):
            raise ValueError('检测到 SQLite 日志，请先关闭其他数据库程序并完成恢复。')
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as old:
            if old.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
                raise ValueError('数据库完整性检查失败，未迁移。')
            raw=path.read_bytes()
        with closing(sqlite3.connect(':memory:')) as check:
            check.deserialize(raw)
            if check.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
                raise ValueError('内存副本校验失败，未迁移。')
        _save(path,raw,backup=True)
        return status(path)


class Database(sqlite3.Connection):
    """Callers use closing(connect()) and a transaction context for writes."""
    def __exit__(self,*exc):
        result=super().__exit__(*exc)
        if self.protected and exc[0] is None and (self.total_changes or
                self.execute('PRAGMA schema_version').fetchone()[0]!=self.version):
            _save(self.path,self.serialize())
        return result

    def close(self):
        try:
            super().close()
        finally:
            if getattr(self,'guard',None):
                self.guard.__exit__(None,None,None)
                self.guard=None


def connect(path):
    guard=_exclusive(path)
    guard.__enter__()
    db=None
    try:
        new=not path.exists()
        protected=SUPPORTED if new else status(path)['encrypted']
        db=sqlite3.connect(':memory:' if protected else path,timeout=5,factory=Database)
        db.row_factory=sqlite3.Row
        db.protected=protected
        db.path=path
        if protected:
            if not new:
                db.deserialize(_dpapi(path.read_bytes()[len(HEADER):],False))
            db.execute('PRAGMA temp_store=MEMORY')
            db.version=db.execute('PRAGMA schema_version').fetchone()[0]
        db.guard=guard
        return db
    except BaseException:
        if db is not None:
            db.close()
        guard.__exit__(None,None,None)
        raise


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='仅向不存在的新文件备份或恢复同账户加密副本。请先停止服务。')
    parser.add_argument('source',type=Path)
    parser.add_argument('target',type=Path)
    parser.add_argument('--confirm-copy',action='store_true',required=True)
    parser.add_argument('--restore-review',action='store_true',help='新目录恢复，停用记忆并暂停依赖任务')
    args=parser.parse_args()
    snapshot_copy(args.source.resolve(strict=True),args.target.absolute(),restore_review=args.restore_review)
    print('已验证并创建加密副本。原文件未替换。')

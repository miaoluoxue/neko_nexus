import json
import sqlite3
from contextvars import ContextVar
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path
from . import decoder

BOUND = ContextVar('nexus_bound', default=None)
DIRECT = ContextVar('nexus_direct', default=False)
DB = Path(__file__).resolve().parents[1] / 'data/user/sandbox/queue.db'


@contextmanager
def queue():
    with closing(sqlite3.connect(DB, timeout=1)) as db:
        db.execute('PRAGMA secure_delete=ON')
        with db:
            yield db


def session():
    if DB.is_file():
        try:
            with queue() as db:
                row = db.execute('SELECT token,port,beat FROM live').fetchone()
            if row and 0 <= time.time()-row[2] < 2 and 1024 <= row[1] <= 65535:
                if BOUND.get() not in (None, row[:2]):
                    raise ConnectionError('控制器已切换')
                return row[:2]
        except (sqlite3.Error, TypeError):
            pass
    raise ConnectionError('隔离控制器未就绪，已禁止外联')


def process(mode, raw, field=(), shape='any'):
    if DIRECT.get():
        if len(raw) > 8388608:
            raise ValueError('输入超限')
        result = decoder.decode(mode, raw, field, shape)
        if mode in ('image', 'preview'):
            if len(result) > 5242880:
                raise ValueError('图片过大')
            return result
        return result.decode()
    token, _ = session()
    key = uuid.uuid4().hex
    header = json.dumps(dict(mode=mode, field=field, shape=shape)).encode()
    if len(header) >= 4095 or len(raw) > 8388608:
        raise ValueError('输入超限')
    until = time.monotonic() + 7
    with queue() as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT count(*) FROM tasks').fetchone()[0] >= 4:
            raise ConnectionError('隔离队列繁忙')
        db.execute('INSERT INTO tasks VALUES (?,?,?,NULL)', (key, token, header+b'\n'+raw))
    try:
        while time.monotonic() < until and session()[0] == token:
            with queue() as db:
                row = db.execute('SELECT output FROM tasks WHERE id=?', (key,)).fetchone()
            if not row:
                break
            result = row[0]
            if result is not None:
                if not result or len(result) > 5242880:
                    raise ValueError('沙箱拒绝响应')
                if mode in ('image','preview'):
                    if not result.startswith(b'\xff\xd8') or not result.endswith(b'\xff\xd9'):
                        raise ValueError('非规范图片')
                    return result
                if len(result) > 10000:
                    raise ValueError('文本过长')
                return result.decode()
            time.sleep(.08)
        raise ConnectionError('沙箱未完成任务')
    finally:
        with queue() as db:
            db.execute('DELETE FROM tasks WHERE id=?', (key,))

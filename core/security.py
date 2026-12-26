import hashlib
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from . import traffic

DB = Path(__file__).resolve().parents[1] / 'data/user/security/reviews.sqlite3'


def fingerprint(source, host=''):
    details = ['policy-3', traffic.revision(), host, source if isinstance(source, dict) else asdict(source)]
    raw = json.dumps(details, sort_keys=True, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


@contextmanager
def database():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=2)
    try:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS permits (id TEXT PRIMARY KEY, digest TEXT, scope TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS events (time TEXT, id TEXT, digest TEXT, scope TEXT, result TEXT)')
            yield db
    finally:
        db.close()


def event(db, key, digest, scope, result):
    db.execute('INSERT INTO events VALUES (CURRENT_TIMESTAMP,?,?,?,?)', (key, digest[:16], scope, result))
    db.execute('DELETE FROM events WHERE rowid <= (SELECT MAX(rowid)-500 FROM events)')


def decide(key, digest, scope):
    if scope not in ('test', 'chat', 'revoke'):
        raise ValueError('未知权限')
    with database() as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prompts'").fetchone():
            db.execute('DELETE FROM prompts WHERE id=?', (key,))
        db.execute('DELETE FROM permits WHERE id=?', (key,))
        if scope != 'revoke':
            db.execute('INSERT INTO permits VALUES (?,?,?)', (key, digest, scope))
        event(db, key, digest, scope, '撤销' if scope == 'revoke' else '本机批准')


def report():
    if not DB.exists():
        return {}, []
    with database() as db:
        permits = {(k, d): s for k, d, s in db.execute('SELECT * FROM permits')}
        history = db.execute('SELECT * FROM events ORDER BY rowid DESC LIMIT 50').fetchall()
        return permits, history


def permitted(key, digest, scope, audit=True):
    try:
        with database() as db:
            row = db.execute('SELECT scope FROM permits WHERE id=? AND digest=?', (key, digest)).fetchone()
            ok = bool(row and scope in ('test', 'chat') and row[0] in ('chat', scope))
            if audit:
                event(db, key, digest, scope, '准许请求' if ok else '拦截')
            return ok
    except (OSError, sqlite3.Error):
        return False


def require(key, digest, scope):
    if not permitted(key, digest, scope):
        raise PermissionError('未通过本机审查或权限记录不可用')

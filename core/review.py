import sqlite3
import time
import uuid

from . import security, traffic


def inspect(row, policy):
    problems, warnings = [], []
    hosts = row.get('hosts') or [row['host']]
    if not all(traffic.valid_host(h) for h in hosts):
        problems.append('包含非公开或无效域名，请更换平台。')
    if row.get('kind') in ('video', 'link'):
        problems.append('隔离模式不交付视频或外链，请更换返回类型。')
    if row.get('method') == 'POST':
        warnings.append('POST 可能改变服务端数据，只允许只读查询。')
    if len(hosts) > 1:
        warnings.append('允许在多个已声明域名间取图，请留意访问范围。')
    try:
        traffic.outbound(row['path'], row['query'], fixed=True, media=row.get('kind','image') == 'image')
    except ValueError:
        problems.append('路径或固定参数不符合外发规则，请移除凭据、隐私或异常路径。')
    if row.get('input'):
        warnings.append('该接口会接收查询值，只能使用本机允许的值。')
        if policy is not None:
            choices = policy.get('inputs', {}).get(row['id'], [])
            if not choices:
                problems.append('该接口尚未配置允许发送的输入值。')
            else:
                try:
                    for value in choices:
                        traffic.outbound('/', {row['input']: value})
                except ValueError:
                    problems.append('输入允许列表包含不符合外发规则的值。')
    result = '阻止接入' if problems else '需留意' if warnings else '规则通过'
    return dict(result=result, problems=problems, warnings=warnings)


def annotate(rows):
    try:
        policy = traffic.policy()
    except PermissionError:
        policy = None
    for row in rows:
        row['review'] = inspect(row, policy)


def record(rows, scope):
    with security.database() as db:
        for row in rows:
            security.event(db, row['id'], row['digest'], scope, row['review']['result'])


def desktop_ready(token):
    if not security.DB.is_file():
        return False
    try:
        with security.database() as db:
            row = db.execute('SELECT token,beat FROM desktop').fetchone()
            return bool(row and row[0] == token and 0 <= time.time() - row[1] < 5)
    except (OSError, sqlite3.Error):
        return False


def request(row, scope, token):
    if scope not in ('test', 'chat') or row['review']['problems'] or not desktop_ready(token):
        raise ValueError('未通过审查或本机确认窗口不可用。')
    with security.database() as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM prompts WHERE expires>?', (time.time(),)).fetchone():
            raise ValueError('请先处理桌面上的确认请求。')
        db.execute('DELETE FROM prompts')
        db.execute('INSERT INTO prompts VALUES (?,?,?,?,?,?)',
                   (uuid.uuid4().hex, token, row['id'], row['digest'], scope, time.time()+45))
        security.event(db, row['id'], row['digest'], scope, '等待桌面确认')


def prepare(token):
    with security.database() as db:
        db.execute('CREATE TABLE IF NOT EXISTS desktop(token TEXT,beat REAL)')
        db.execute('CREATE TABLE IF NOT EXISTS prompts(ticket TEXT,token TEXT,id TEXT,digest TEXT,scope TEXT,expires REAL)')
        db.execute('DELETE FROM desktop')
        db.execute('DELETE FROM prompts')
        db.execute('INSERT INTO desktop VALUES (?,?)', (token, time.time()))


def handle(token, snapshot, confirm, alive):
    with security.database() as db:
        db.execute('UPDATE desktop SET beat=? WHERE token=?', (time.time(), token))
        pending = db.execute('SELECT ticket,id,digest,scope,expires FROM prompts WHERE token=?', (token,)).fetchone()
    if not pending:
        return
    ticket, key, digest, scope, expires = pending

    def current():
        if scope not in ('test', 'chat') or not alive() or time.time() >= expires:
            return None
        state = snapshot()
        if state['controller'] and state['policyReady']:
            return next((r for r in state['rows'] if r['id'] == key and r['digest'] == digest and not r['review']['problems']), None)
        return None

    row = current()
    approved = bool(row and confirm(row, scope) and current())
    with security.database() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('DELETE FROM prompts WHERE ticket=? AND token=?', (ticket, token)).rowcount:
            return
        if approved and time.time() < expires and alive():
            db.execute('INSERT OR REPLACE INTO permits VALUES (?,?,?)', (key,digest,scope))
            event_scope = '桌面批准'
        else:
            event_scope = '未批准或过期'
        security.event(db, key, digest, scope, event_scope)

import sqlite3
import time
import uuid

from . import security, traffic, registry


def inspect(row, policy, direct=False):
    problems, warnings = [], []
    hosts = row.get('hosts') or [row['host']]
    if not all(traffic.valid_host(h) for h in hosts):
        problems.append('包含非公开或无效域名，请更换平台。')
    if row.get('kind') == 'link':
        problems.append('暂不交付外链，请更换返回类型。')
    if row.get('kind') == 'video':
        warnings.append('视频由浏览器解码，未转码或审核画面。仅预览可信来源的 MP4，最多 3 MiB。')
        if row.get('method') != 'GET':
            problems.append('视频仅支持 GET 请求。')
    if row.get('method') == 'POST':
        warnings.append('POST 可能改变服务端数据，只允许只读查询。')
    if len(hosts) > 1:
        warnings.append('允许在多个已声明域名间取图，请留意访问范围。')
    try:
        traffic.outbound(row['path'], row['query'], fixed=True, media=row.get('kind','image') in ('image','video'))
    except ValueError:
        problems.append('路径或固定参数不符合外发规则，请移除凭据、隐私或异常路径。')
    if row.get('input'):
        warnings.append('服务商会收到查询值，请勿发送隐私信息。' if direct else '该接口会接收查询值，只能使用本机允许的值。')
        if not direct and policy is not None:
            choices = policy.get('inputs', {}).get(row['id'], [])
            if not choices:
                problems.append('该接口尚未配置允许发送的输入值。')
            else:
                try:
                    for value in choices:
                        traffic.outbound('/', {row['input']: value})
                except ValueError:
                    problems.append('输入允许列表包含不符合外发规则的值。')
    high = registry.high_risk(row)
    result = '阻止接入' if problems else '高风险' if high else '需留意' if warnings else '规则通过'
    return dict(result=result, high=high, problems=problems, warnings=warnings)


def annotate(rows, direct=False):
    try:
        policy = traffic.policy()
    except PermissionError:
        policy = None
    for row in rows:
        row['review'] = inspect(row, policy, direct)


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
    if row.get('kind') == 'video' and scope != 'test':
        raise ValueError('视频仅支持面板测试')
    if scope not in ('test', 'chat', 'trial') or row.get('quarantine') or row['review']['problems'] or not desktop_ready(token):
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


def obstacle(row, state):
    if row.get('kind') == 'video':
        return '视频仅支持面板手动测试'
    if row.get('quarantine'):
        return '接口已隔离'
    if state.get('direct'):
        return '按开关使用时仅检查配置，需要实测请点击测试'
    if row['review']['problems']:
        return '配置存在拦截项'
    if row.get('method','GET') != 'GET' or row.get('input'):
        return '不自动提交 POST 或动态输入'
    if not state['enabled'] or row['category'] in state['blockedCategories'] or row['provider'] in state['disabled']:
        return '上级开关已关闭'
    if not state['policyReady'] or not state['controller']:
        return '隔离控制器或出口策略未就绪'
    if not state['desktop']:
        return '桌面确认不可用'
    return ''


def submit(row, state, channel):
    reason = obstacle(row, state)
    if reason:
        return '未实测：' + reason
    try:
        request(row, 'trial', channel.session()[0])
        return '等待本机确认一次试取；完成后请刷新安全审查记录。'
    except (ValueError, ConnectionError):
        return '未实测：存在待处理的确认或控制器已停止'


def handle(token, snapshot, confirm, alive, observe=None):
    with security.database() as db:
        db.execute('UPDATE desktop SET beat=? WHERE token=?', (time.time(), token))
        pending = db.execute('SELECT ticket,id,digest,scope,expires FROM prompts WHERE token=?', (token,)).fetchone()
    if not pending:
        return
    ticket, key, digest, scope, expires = pending

    def current():
        if scope not in ('test', 'chat', 'trial') or not alive() or time.time() >= expires:
            return None
        state = snapshot()
        if not state.get('direct') and state['controller'] and state['policyReady']:
            row = next((r for r in state['rows'] if r['id'] == key and r['digest'] == digest
                        and not r.get('quarantine') and not r['review']['problems']), None)
            if scope == 'trial' and row:
                state['desktop'] = True
                if obstacle(row,state):
                    return None
            return row
        return None

    row = current()
    decision = confirm(row, scope) if row else False
    approved = bool(decision is True and current())
    if scope == 'trial':
        def valid():
            with security.database() as db:
                exists = db.execute('SELECT 1 FROM prompts WHERE ticket=? AND token=?',(ticket,token)).fetchone()
            return bool(exists and current())
        outcome = observe(row, valid) if approved and observe and valid() else '未实测：未确认或请求已过期'
        if decision == 'too_long':
            outcome = '未实测：配置过长，无法完整展示'
        with security.database() as db:
            if db.execute('DELETE FROM prompts WHERE ticket=? AND token=?',(ticket,token)).rowcount:
                security.event(db,key,digest,'trial',outcome)
        return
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

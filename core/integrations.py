import re
from collections import deque
from datetime import datetime
from threading import Lock

from . import registry as reg, categories

EVENTS = deque(maxlen=80)
LOCK = Lock()
KINDS = ('text', 'json', 'image', 'video', 'link')


def record(key, origin, status, elapsed):
    with LOCK:
        EVENTS.appendleft(dict(id=key, origin=origin, status=status, ms=elapsed,
                               time=datetime.now().strftime('%m-%d %H:%M:%S')))


def events():
    with LOCK:
        return list(EVENTS)


def platforms(data):
    return {**{s.provider: s.hosts[0] for s in reg.SOURCES}, **data.get('platforms', {})}


def validate(row, hosts):
    fields = {'id', 'name', 'provider', 'capability', 'description', 'path', 'kind', 'method',
              'input', 'field', 'query', 'priority'}
    if not isinstance(row, dict) or set(row) - {'aliases', 'hint'} != fields:
        raise ValueError('接口定义不完整')
    aliases, hint = row.get('aliases', []), row.get('hint', '')
    if not isinstance(aliases, list) or len(aliases) > 10 or not all(
            isinstance(a, str) and a.strip() and len(a) <= 32 and a.isprintable() for a in aliases):
        raise ValueError('最多填写十个常用说法，每个不超过 32 字')
    if not isinstance(hint, str) or len(hint) > 80 or (hint and not hint.isprintable()):
        raise ValueError('输入说明请用 80 字以内的单行文本')
    for k in fields - {'priority', 'query'}:
        if not isinstance(row[k], str) or len(row[k]) > 180:
            raise ValueError('字符串字段过长或无效')
    if not all(reg.ID.fullmatch(row[k]) for k in ('id', 'capability')) or not row['name'].strip():
        raise ValueError('填写名称；接口与能力编号使用小写字母、数字、下划线')
    if row['provider'] not in hosts or row['method'] not in ('GET', 'POST') or row['kind'] not in KINDS:
        raise ValueError('平台或请求类型无效')
    if not re.fullmatch(r'/(?!/)[\w./~-]*', row['path'], re.ASCII) or '..' in row['path']:
        raise ValueError('路径以 / 开头，参数请单独填写')
    if type(row['priority']) is not int or not 0 <= row['priority'] <= 100:
        raise ValueError('优先级范围是 0 至 100')
    if row['field'] and not re.fullmatch(r'[\w-]+(?:\.[\w-]+){0,11}', row['field']):
        raise ValueError('字段请用点分隔，例如 data.items.0.url')
    params = row['query']
    if not isinstance(params, dict) or len(params) > 20 or row['input'] in params:
        raise ValueError('固定参数过多或与动态参数重名')
    for key in [*params, *([row['input']] if row['input'] else [])]:
        if not re.fullmatch(r'[\w-]{1,64}', key) or re.search('password|secret|token|key|auth|cookie', key, re.I):
            raise ValueError('参数名无效或含凭据字段')
    if not all(type(v) in (int, float, str, bool) and len(str(v)) <= 512 for v in params.values()):
        raise ValueError('参数只能是简短文本、数字或布尔值')


def change_service(data, change):
    act, key = change['action'], change['id']
    services = data.setdefault('services', [])
    hosts = data.setdefault('platforms', {})
    if act == 'platform_add':
        host = change['host'].lower()
        if not reg.ID.fullmatch(key) or key in platforms(data) or not reg.HOST.fullmatch(host):
            raise ValueError('请使用唯一的平台编号和完整公网域名，不含协议或路径')
        hosts[key] = host
        return
    if act == 'platform_delete':
        if key not in hosts or any(r['provider'] == key for r in services):
            raise ValueError('不能移除内置平台或仍有关联接口的平台')
        del hosts[key]
        return
    existing = next((r for r in services if r['id'] == key), None)
    if act != 'service_add' and not existing:
        raise ValueError('接口不存在')
    if existing:
        services.remove(existing)
    if act != 'service_delete':
        row = change['row']
        validate(row, platforms(data))
        if key != row['id'] or (existing and act == 'service_add') or key in {s.key for s in reg.catalog(data)}:
            raise ValueError('编号已使用或不一致')
        for other in services:
            if other['capability'] == row['capability'] and (other['kind'] != row['kind'] or bool(other['input']) != bool(row['input'])):
                raise ValueError('同一能力的来源需保持相同返回类型与输入要求')
        services.append(row)
    data['sources'] = [k for k in data['sources'] if k != key]
    data['no_chat'] = sorted((set(data.get('no_chat', [])) - {key}) | ({key} if act != 'service_delete' else set()))


def active(data, chat=True):
    if not data or not data['enabled']:
        return []
    rows = []
    for row in data.get('services', []):
        if row['id'] not in data['sources'] or row['provider'] in data.get('disabled_providers', []):
            continue
        if not categories.enabled(data, row['id'], row['kind']):
            continue
        if chat and row['id'] in data.get('no_chat', []):
            continue
        validate(row, platforms(data))
        rows.append(row)
    return sorted(rows, key=lambda row: -row['priority'])

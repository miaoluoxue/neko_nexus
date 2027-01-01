import math
import re
from collections import deque
from datetime import datetime
from threading import Lock

from . import registry as reg, categories
from .traffic import sensitive_name, valid_host, outbound

EVENTS = deque(maxlen=80)
LOCK = Lock()
KINDS = ('text', 'json', 'card', 'image', 'video', 'link')


def record(key, origin, status, elapsed):
    with LOCK:
        EVENTS.appendleft(dict(id=key, origin=origin, status=status, ms=elapsed,
                               time=datetime.now().strftime('%m-%d %H:%M:%S')))


def events():
    with LOCK:
        return list(EVENTS)


def platforms(data, issues=None):
    hosts = {s.provider: s.hosts[0] for s in reg.SOURCES}
    extra = data.get('platforms', {})
    if not isinstance(extra, dict):
        reg.issue(issues, '平台列表格式无效')
        return hosts
    for i, (key, host) in enumerate(extra.items(), 1):
        if (not isinstance(key, str) or not reg.ID.fullmatch(key) or key in hosts
                or not isinstance(host, str) or not valid_host(host)):
            reg.issue(issues, f'平台 #{i}：编号重复、编号或域名无效')
            continue
        hosts[key] = host
    return hosts


def validate(row, hosts):
    fields = {'id', 'name', 'provider', 'capability', 'description', 'path', 'kind', 'method',
              'input', 'field', 'query', 'priority'}
    if isinstance(row, dict) and row.get('kind') == 'card':
        columns, limit = row.get('columns'), row.get('limit')
        if type(limit) is not int or not 1 <= limit <= 10:
            raise ValueError('列表条数应为 1 至 10')
        if not isinstance(columns, list) or not 1 <= len(columns) <= 4:
            raise ValueError('请选择 1 至 4 个列表字段')
        seen = set()
        if not isinstance(row.get('field'), str) or any(sensitive_name(k) for k in row['field'].split('.')):
            raise ValueError('列表路径无效或含敏感字段')
        for col in columns:
            if not isinstance(col, dict) or set(col) != {'path', 'label'}:
                raise ValueError('列表字段定义无效')
            path, label = col['path'], col['label']
            if (not isinstance(path, str) or len(path) > 80 or path in seen
                    or not re.fullmatch(r'[\w-]+(?:\.[\w-]+){0,7}', path)
                    or any(sensitive_name(k) for k in path.split('.'))
                    or not isinstance(label, str) or len(label) > 12 or not label.isprintable()):
                raise ValueError('检查字段路径、重复项、敏感字段或标签长度（最多 12 字）')
            seen.add(path)
        fields.update(('columns','limit'))
    if not isinstance(row, dict) or set(row) - {'aliases', 'hint'} != fields:
        raise ValueError('接口定义不完整')
    aliases, hint = row.get('aliases', []), row.get('hint', '')
    if not isinstance(aliases, list) or len(aliases) > 10 or not all(
            isinstance(a, str) and a.strip() and len(a) <= 32 and a.isprintable() for a in aliases):
        raise ValueError('最多填写十个常用说法，每个不超过 32 字')
    if not isinstance(hint, str) or len(hint) > 80 or (hint and not hint.isprintable()):
        raise ValueError('输入说明请用 80 字以内的单行文本')
    for k in fields - {'priority', 'query', 'columns', 'limit'}:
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
        if not isinstance(key, str) or not re.fullmatch(r'[\w-]{1,64}', key) or sensitive_name(key):
            raise ValueError('参数名无效或含凭据字段')
    if not all(type(v) in (int, float, str, bool) and len(str(v)) <= 512
               and (not isinstance(v, float) or math.isfinite(v)) for v in params.values()):
        raise ValueError('参数只能是简短文本、数字或布尔值')


def valid_services(data, hosts, issues=None):
    fixed = {s.key for s in reg.SOURCES}
    counts = reg.id_counts(data)
    for i, row in enumerate(reg.entries(data, 'services', issues), 1):
        key = reg.row_id(row)
        if key in fixed or counts[key] > 1:
            reg.issue(issues, f'通用接口 #{i}：编号重复')
            continue
        try:
            validate(row, hosts)
        except ValueError:
            reg.issue(issues, f'通用接口 #{i}：平台、参数或接口定义无效')
            continue
        yield row


def change_service(data, change):
    act, key = change['action'], change['id']
    if act in ('platform_add', 'platform_delete'):
        hosts = data.setdefault('platforms', {})
        if not isinstance(hosts, dict) or not isinstance(key, str):
            raise ValueError('平台配置无效')
        if act == 'platform_add':
            host = change.get('host')
            host = host.lower() if isinstance(host, str) else ''
            if not reg.ID.fullmatch(key) or key in hosts or key in platforms(data) or not valid_host(host):
                raise ValueError('请使用唯一的平台编号和完整公网域名，不含协议或路径')
            hosts[key] = host
        else:
            if key not in hosts or any(s.provider == key for s in reg.SOURCES) or any(
                    isinstance(r, dict) and r.get('provider') == key for r in reg.entries(data, 'services')):
                raise ValueError('不能移除内置平台或仍有关联接口的平台')
            del hosts[key]
        return
    services = data.setdefault('services', [])
    if not isinstance(services, list):
        raise ValueError('接口列表格式无效')
    reg.unique_id(data, key, act == 'service_add')
    index = next((i for i, r in enumerate(services) if reg.row_id(r) == key), None)
    if act != 'service_add' and index is None:
        raise ValueError('接口不存在')
    if act == 'service_delete':
        services.pop(index)
    else:
        row = change['row']
        hosts = platforms(data)
        validate(row, hosts)
        if key != row['id']:
            raise ValueError('编号不一致')
        for other in valid_services(data, hosts):
            if other['id'] == key or other['capability'] != row['capability']:
                continue
            if other['kind'] != row['kind'] or bool(other['input']) != bool(row['input']):
                raise ValueError('同一能力的来源需保持相同返回类型与输入要求')
        if index is None:
            services.append(row)
        else:
            services[index] = row
    data['sources'] = [k for k in data['sources'] if k != key]
    data['no_chat'] = sorted((set(data.get('no_chat', [])) - {key}) | ({key} if act != 'service_delete' else set()))


def active(data, chat=True):
    if not data or not data['enabled']:
        return []
    rows = []
    hosts = platforms(data)
    for row in valid_services(data, hosts):
        if row['kind'] == 'link' or (row['kind'] == 'video' and (chat or row['method'] != 'GET')):
            continue
        definition = reg.definition_id(row, hosts[row['provider']])
        if reg.quarantine_reason(data, row['id'], row, definition):
            continue
        if data.get('direct') is True:
            if not reg.matches_switch(data, row['id'], definition):
                continue
            try:
                outbound(row['path'], row['query'], fixed=True, media=row['kind'] in ('image','video'))
            except ValueError:
                continue
        if row['id'] not in data['sources'] or row['provider'] in data.get('disabled_providers', []):
            continue
        if not categories.enabled(data, row['id'], row['kind']):
            continue
        if chat and row['id'] in data.get('no_chat', []):
            continue
        rows.append(row)
    return sorted(rows, key=lambda row: -row['priority'])

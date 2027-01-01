import hashlib
import json
import os
from tempfile import NamedTemporaryFile
from threading import Lock
from urllib.parse import parse_qsl, urlsplit

from . import preferences, registry as reg, integrations as api, categories as cat, security, traffic, review
from ..sandbox import channel

LOCK = Lock()


def snapshot():
    data = reg.settings(raw=True)
    if data is None:
        raise ValueError('配置无法读取，请检查 settings.json，未覆盖原文件。')
    revision = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    permits, audit = security.report()
    issues = list(reg.ISSUES)
    hosts = api.platforms(data, issues)
    rows = []
    for s in reg.catalog(data, issues):
        url = urlsplit(s.url)
        rows.append(dict(name=reg.THEMES[s.theme] + ' · ' + reg.SHAPES[s.shape], digest=security.fingerprint(s), hosts=list(s.hosts), id=s.key, provider=s.provider, host=url.hostname, theme=s.theme, shape=s.shape,
                         path=url.path, query=dict(parse_qsl(url.query, keep_blank_values=True)),
                         field=list(s.field), builtin=s in reg.SOURCES, enabled=s.key in data['sources'],
                         definition=reg.definition_id(s)))
    for r in api.valid_services(data, hosts, issues):
        host = hosts[r['provider']]
        rows.append(dict(r, digest=security.fingerprint(r, host), host=host,
                         builtin=False, enabled=r['id'] in data['sources'], definition=reg.definition_id(r, host)))
    for row in rows:
        row['permit'] = permits.get((row['id'], row['digest']), 'blocked')
        row['category'] = cat.group(data, row['id'], row.get('kind', 'image'))
        row['chat'] = row.get('kind') != 'video' and row['id'] not in data.get('no_chat', [])
        if row['enabled'] and not reg.matches_switch(data, row['id'], row['definition']):
            row['enabled'] = row['chat'] = False
            issues.append(row['id'] + '：接口定义已变化，请查看审查详情后重新开启。')
    try:
        token, _ = channel.session()
        controller = True
        desktop = review.desktop_ready(token)
    except ConnectionError:
        controller = desktop = False
    default = data.get('default_platform')
    direct = security.switched(data)
    review.annotate(rows, direct)
    for row in rows:
        row['quarantine'] = reg.quarantine_reason(data, row['id'], row, row['definition'])
        if row['quarantine']:
            row['enabled'] = row['chat'] = False
    return dict(direct=direct, desktop=desktop, preferences=preferences.load(), issues=issues, imageOptions=reg.OPTIONS, controller=controller, policyReady=traffic.revision() != 'offline', audit=audit, categories=cat.names(data), presets=list(cat.PRESETS['names']),
                defaultCategory=data.get('default_category', 'other'), defaultPlatform=default if isinstance(default, str) and default in hosts else '',
                blockedCategories=data.get('disabled_categories', []), platforms=hosts, fixed=list({s.provider for s in reg.SOURCES}), events=api.events(),
                revision=revision, rows=rows, enabled=data['enabled'], disabled=data.get('disabled_providers', []))


def update(revision, change):
    with LOCK:
        state = snapshot()
        if state['revision'] != revision:
            raise ValueError('配置已更新，请刷新后再编辑。')
        data = reg.settings(raw=True)
        if not data or hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest() != revision:
            raise ValueError('配置已变更，请刷新。')
        action, key, flag = change.get('action'), change.get('id'), change.get('value')
        if action in ('global', 'source', 'provider', 'direct') and type(flag) is not bool:
            raise ValueError('开关值错误')
        keys = set(data['sources'])
        if state['direct']:
            # 失配的来源不能随下一次保存重新启用。
            stale = {r['id'] for r in state['rows'] if not r['enabled'] and r['id'] in keys}
            keys -= stale
            data['sources'] = sorted(keys)
            data['no_chat'] = sorted(set(data.get('no_chat', [])) | stale)
        current = next((r for r in state['rows'] if r['id'] == key), None)
        if current and current.get('kind') == 'video' and action == 'chat' and flag is True:
            raise ValueError('视频仅支持面板预览。')
        if current and current['quarantine'] and (
                action == 'request_permit' or (action in ('source', 'chat') and flag is True)):
            raise ValueError('接口已隔离，请查看风险详情后再决定是否解除。')
        if action in ('service_delete', 'service_edit', 'delete', 'edit') and not current:
            raise ValueError('只能修改有效且编号唯一的来源')
        if action in ('source', 'chat') and flag is True and current and state['direct'] and current['review']['problems']:
            raise ValueError('请先处理审查详情中的阻止项。')
        if action in ('review', 'review_all', 'request_permit'):
            if action != 'review_all' and not current:
                raise ValueError('接口已变更，请刷新。')
            if action == 'request_permit':
                if state['direct']:
                    raise ValueError('按开关使用时无需申请隔离许可')
                if flag not in ('test','chat'):
                    raise ValueError('许可类型无效')
                if not state['policyReady'] or change.get('digest') != current['digest']:
                    raise ValueError('请刷新配置并核对出口策略。')
                review.request(current, flag, channel.session()[0])
            else:
                review.record(state['rows'] if action == 'review_all' else [current], 'manual')
            result = snapshot()
            if action == 'review':
                result['trial'] = review.submit(current, result, channel)
            return result
        if action == 'revoke' and current:
            security.decide(key, current['digest'], 'revoke')
            return snapshot()
        group = change.get('category')
        saving = action in ('service_add', 'service_edit', 'add', 'edit')
        if saving and change.get('newCategory'):
            group = cat.change(data, 'category_add', '', change['newCategory'])
        if action in ('service_add', 'service_edit') and change.get('newHost'):
            api.change_service(data, dict(action='platform_add', id=change['row']['provider'], host=change['newHost']))
        if action in ('isolate', 'release'):
            if not current or change.get('digest') != current['digest']:
                raise ValueError('配置已变化，请重新查看风险详情。')
            manual = set(data.get('quarantined', []))
            accepted = data.setdefault('risk_accepted', {})
            if action == 'isolate':
                manual.add(key)
                accepted.pop(key, None)
            else:
                if not current['quarantine'] or change.get('acknowledged') is not True:
                    raise ValueError('请先确认已了解该接口的风险。')
                if current['review']['problems']:
                    raise ValueError('请先修复阻止项，确认风险不能解除这些限制。')
                manual.discard(key)
                if current['review']['high']:
                    accepted[key] = current['definition']
            data['quarantined'] = sorted(manual)
            keys.discard(key)
            data['no_chat'] = sorted(set(data.get('no_chat', [])) | {key})
            security.decide(key, current['digest'], 'revoke')
        elif action.startswith('category_'):
            cat.change(data, action, key, flag)
        elif action == 'classify' and key in {r['id'] for r in state['rows']}:
            cat.assign(data, key, flag)
        elif action == 'default_platform' and (not key or key in api.platforms(data)):
            data['default_platform'] = key
        elif action in ('platform_add', 'platform_delete', 'service_add', 'service_edit', 'service_delete'):
            api.change_service(data, change)
            keys = set(data['sources'])
        elif action == 'chat' and type(flag) is bool and key in {r['id'] for r in state['rows']}:
            blocked = set(data.get('no_chat', []))
            (blocked.discard if flag else blocked.add)(key)
            data['no_chat'] = sorted(blocked)
        elif action == 'direct':
            data['direct'] = flag
        elif action == 'global':
            data['enabled'] = flag
        elif action == 'provider' and key in api.platforms(data):
            disabled = set(data.get('disabled_providers', []))
            (disabled.discard if flag else disabled.add)(key)
            data['disabled_providers'] = sorted(disabled)
        elif action == 'source' and key in {r['id'] for r in state['rows']}:
            (keys.add if flag else keys.discard)(key)
        elif action in ('add', 'edit', 'delete'):
            reg.unique_id(data, key, action == 'add')
            rows = data.setdefault('custom', [])
            if not isinstance(rows, list):
                raise ValueError('自定义壁纸列表格式无效')
            index = next((i for i, r in enumerate(rows) if reg.row_id(r) == key), None)
            if action != 'add' and index is None:
                raise ValueError('只能修改自定义来源')
            if action == 'delete':
                rows.pop(index)
                keys.discard(key)
            else:
                item = change['row']
                if reg.row_id(item) != key:
                    raise ValueError('编号不一致')
                reg.custom_source(item, {s.provider: s.hosts for s in reg.SOURCES})
                if action == 'add':
                    if len(rows) >= 200:
                        raise ValueError('自定义壁纸数量已达上限')
                    rows.insert(0, item)
                    keys.discard(key)
                else:
                    rows[index] = item
        else:
            raise ValueError('未知操作或来源')
        if saving and group:
            cat.assign(data, key, group)
            if change.get('remember') is True:
                data['default_category'] = group
                data['default_platform'] = change['row']['provider']
        if saving:
            data.get('risk_accepted', {}).pop(key, None)
            keys.discard(key)
            data['no_chat'] = sorted(set(data.get('no_chat', [])) | {key})
        if action in ('service_delete', 'delete'):
            data.get('risk_accepted', {}).pop(key, None)
            data['quarantined'] = sorted(set(data.get('quarantined', [])) - {key})
            data.get('membership', {}).pop(key, None)
            data['no_chat'] = sorted(set(data.get('no_chat', [])) - {key})
        if action == 'platform_delete':
            if key == data.get('default_platform'):
                data.pop('default_platform')
            data['disabled_providers'] = sorted(set(data.get('disabled_providers', [])) - {key})
        if security.switched(data):
            bindings = {r['id']: r['definition'] for r in state['rows'] if r['id'] in keys}
            if action == 'direct' and not state['direct']:
                # 首次切换只接纳确认页展示的有效来源。
                bindings = {r['id']: r['definition'] for r in state['rows'] if r['enabled']
                            and not review.inspect(r, None, direct=True)['problems']}
            data['direct_sources'] = bindings
            keys = set(bindings)
        else:
            data.pop('direct_sources', None)
        data['sources'] = sorted(keys)
        if current and action in ('service_delete', 'service_edit', 'delete', 'edit'):
            security.decide(key, current['digest'], 'revoke')
        path = reg.SETTINGS
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with NamedTemporaryFile('w', dir=path.parent, encoding='utf8', delete=False) as temp:
                json.dump(data, temp, ensure_ascii=False, indent=2)
            os.replace(temp.name, path)
        finally:
            if temp is not None and os.path.exists(temp.name):
                os.unlink(temp.name)
        result = snapshot()
        if action in ('isolate', 'release'):
            with security.database() as db:
                security.event(db, key, current['digest'], action,
                               '移入隔离区' if action == 'isolate' else '已确认风险，移回使用区，开关已关闭')
            result['audit'] = security.report()[1]
        if saving:
            saved = next(r for r in result['rows'] if r['id'] == key)
            review.record([saved], 'auto')
            result['trial'] = '保存时仅检查配置，未发起网络请求。'
            result['audit'] = security.report()[1]
        return result

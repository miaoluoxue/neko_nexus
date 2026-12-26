import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

from . import categories
from .traffic import sensitive_name, valid_host

ROOT = Path(__file__).resolve().parents[1]
OPTIONS = json.loads((ROOT / 'data/config/wallpaper/options.json').read_text(encoding='utf8'))
THEMES, SHAPES = OPTIONS['themes'], OPTIONS['shapes']
SETTINGS = ROOT / 'data/config/nexus/settings.json'
LEGACY = ROOT / 'settings.json'
DEFAULT = frozenset(('alcy_pc', 'alcy_mp', 'alcy_moe'))
ID = re.compile(r'[a-z][a-z0-9_]{0,63}')
# 兼容旧适配器的 HOST.fullmatch 调用。
HOST = SimpleNamespace(fullmatch=valid_host)


@dataclass(frozen=True)
class Source:
    key: str
    theme: str
    shape: str
    url: str
    field: tuple[str, ...] = ()
    hosts: tuple[str, ...] = ()
    provider: str = ''


def strings(value):
    return isinstance(value, list) and all(isinstance(v, str) and v for v in value)


def parse_source(item, provider, hosts):
    if not isinstance(item, dict) or item.keys() - {'id', 'theme', 'shape', 'path', 'query', 'field'}:
        raise ValueError('来源字段不受支持')
    key, theme, shape, path = (item.get(k) for k in ('id', 'theme', 'shape', 'path'))
    if not isinstance(key, str) or not ID.fullmatch(key) or not key.startswith(provider + '_'):
        raise ValueError('来源编号必须以平台编号和下划线开头')
    if not isinstance(theme, str) or theme not in THEMES or not isinstance(shape, str) or shape not in SHAPES:
        raise ValueError('主题或方向无效')
    if not isinstance(path, str) or not re.fullmatch(r'/(?!/)[a-zA-Z0-9_./~-]*', path) or '..' in path:
        raise ValueError('路径无效')
    field, query = item.get('field', []), item.get('query', {})
    if not strings(field) or len(field) > 8:
        raise ValueError('图片字段路径无效')
    if not isinstance(query, dict) or not all(type(v) in (str, int) for v in query.values()):
        raise ValueError('查询参数无效')
    if any(not isinstance(k, str) or sensitive_name(k) for k in query):
        raise ValueError('查询参数包含凭据字段')
    url = 'https://' + hosts[0] + path + ('?' + urlencode(query) if query else '')
    return Source(key, theme, shape, url, tuple(field), tuple(hosts), provider)


def row_id(row):
    if isinstance(row, dict) and isinstance(row.get('id'), str):
        return row['id']


def load(directory=ROOT / 'data/packs/wallpaper'):
    sources, issues, seen = {}, [], set()
    for number, file in enumerate(sorted(directory.glob('*.json')), 1):
        try:
            pack = json.loads(file.read_text(encoding='utf-8-sig'))
            if not isinstance(pack, dict) or set(pack) != {'provider', 'hosts', 'sources'}:
                raise ValueError('资源包结构错误')
            provider, hosts, rows = pack['provider'], pack['hosts'], pack['sources']
            if provider != file.stem or not ID.fullmatch(file.stem):
                raise ValueError('平台编号须与文件名相符')
            if not strings(hosts) or not hosts or not all(valid_host(h) for h in hosts):
                raise ValueError('域名无效')
            if not isinstance(rows, list) or not rows:
                raise ValueError('来源列表无效')
        except (OSError, ValueError, RecursionError):
            issues.append(f'壁纸包 #{number}：文件、结构或域名无效')
            continue
        for i, row in enumerate(rows, 1):
            key = row_id(row)
            try:
                source = parse_source(row, provider, hosts)
            except ValueError:
                issues.append(f'壁纸包 #{number} 来源 #{i}：来源定义无效')
                if key and key.startswith(provider + '_'):
                    seen.add(key)
                continue
            if key in seen:
                sources.pop(key, None)
                issues.append(f'壁纸包 #{number} 来源 #{i}：重复编号，全部停用')
                continue
            seen.add(key)
            sources[key] = source
    return tuple(sources.values()), issues


SOURCES, ISSUES = load()


def settings(path=None, *, raw=False):
    # 只有新配置不存在时才读取旧版开关。
    for candidate in (SETTINGS, LEGACY) if path is None else (path,):
        try:
            data = json.loads(candidate.read_text(encoding='utf-8-sig'))
            break
        except FileNotFoundError:
            continue
        except (OSError, ValueError, RecursionError):
            return None
    else:
        data = {'enabled': True, 'sources': list(DEFAULT)}
    if not isinstance(data, dict) or type(data.get('enabled')) is not bool:
        return None
    if not strings(data.get('sources')) or not strings(data.get('disabled_providers', [])):
        return None
    # 面板试用会直接按编号遍历接口，管理写入则始终使用原始配置。
    if not raw and 'services' in data:
        fixed = {s.key for s in SOURCES}
        data['services'] = [r for r in entries(data, 'services') if row_id(r) and r['id'] not in fixed]
    return data


def issue(issues, message):
    if issues is not None:
        issues.append(message)


def entries(data, section, issues=None):
    rows = data.get(section, [])
    if not isinstance(rows, list):
        issue(issues, f'{section}：来源列表格式无效')
        return []
    return rows


def id_counts(data):
    # 坏行也占用编号，避免同名的新定义继承旧开关或许可。
    return Counter(key for section in ('custom', 'services')
                   for r in entries(data, section) if (key := row_id(r)))


def unique_id(data, key, adding):
    if (not isinstance(key, str) or not ID.fullmatch(key) or any(s.key == key for s in SOURCES)
            or id_counts(data)[key] != (0 if adding else 1)):
        raise ValueError('来源编号无效、重复或不存在')


def custom_source(row, hosts):
    if not isinstance(row, dict) or not isinstance(row.get('provider'), str) or row['provider'] not in hosts:
        raise ValueError('请选择已安装平台')
    item = row.copy()
    provider = item.pop('provider')
    source = parse_source(item, provider, hosts[provider])
    if len(source.url) > 2048:
        raise ValueError('来源地址过长')
    return source


def catalog(data, issues=None):
    hosts = {s.provider: s.hosts for s in SOURCES}
    fixed = {s.key for s in SOURCES}
    counts = id_counts(data)
    result = []
    for i, row in enumerate(entries(data, 'custom', issues), 1):
        key = row_id(row)
        if key in fixed or counts[key] > 1:
            issue(issues, f'自定义壁纸 #{i}：编号重复')
            continue
        if len(result) >= 200:
            issue(issues, '自定义壁纸：超出数量上限的来源已跳过')
            break
        try:
            result.append(custom_source(row, hosts))
        except ValueError:
            issue(issues, f'自定义壁纸 #{i}：平台或来源定义无效')
    return (*result, *SOURCES)


def available(path=None, sources=None, chat=True):
    data = settings(path)
    if not data or not data['enabled']:
        return ()
    pool = catalog(data) if sources is None else sources
    disabled = data.get('disabled_providers', [])
    return tuple(s for s in pool if s.key in data['sources'] and s.provider not in disabled
                 and categories.enabled(data, s.key)
                 and (not chat or s.key not in data.get('no_chat', [])))


def allowed(path=None, sources=None):
    return {s.key for s in available(path, sources)}

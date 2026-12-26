import json
import re
from dataclasses import dataclass
from pathlib import Path
from . import categories
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
OPTIONS = json.loads((ROOT / 'data/config/wallpaper/options.json').read_text(encoding='utf8'))
THEMES, SHAPES = OPTIONS['themes'], OPTIONS['shapes']
SETTINGS = ROOT / 'data/config/nexus/settings.json'
LEGACY = ROOT / 'settings.json'
DEFAULT = frozenset(('alcy_pc', 'alcy_mp', 'alcy_moe'))
ID = re.compile(r'[a-z][a-z0-9_]{0,63}')
HOST = re.compile(r'(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}')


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
    url = 'https://' + hosts[0] + path + ('?' + urlencode(query) if query else '')
    return Source(key, theme, shape, url, tuple(field), tuple(hosts), provider)


def load(directory=ROOT / 'data/packs/wallpaper'):
    sources, issues, duplicates = {}, [], set()
    for file in sorted(directory.glob('*.json')):
        try:
            pack = json.loads(file.read_text(encoding='utf-8-sig'))
            if not isinstance(pack, dict) or set(pack) != {'provider', 'hosts', 'sources'}:
                raise ValueError('资源包结构错误')
            provider, hosts, rows = pack['provider'], pack['hosts'], pack['sources']
            if provider != file.stem or not ID.fullmatch(file.stem):
                raise ValueError('平台编号须与文件名相符')
            if not strings(hosts) or not hosts or not all(HOST.fullmatch(h) for h in hosts):
                raise ValueError('域名无效')
            if not isinstance(rows, list) or not rows:
                raise ValueError('来源列表无效')
        except (OSError, ValueError, RecursionError) as exc:
            issues.append(f'{file.name}: {exc}')
            continue
        for i, row in enumerate(rows, 1):
            try:
                source = parse_source(row, provider, hosts)
                if source.key in sources:
                    duplicates.add(source.key)
                    raise ValueError('重复编号，全部停用')
                sources[source.key] = source
            except ValueError as exc:
                issues.append(f'{file.name} #{i}: {exc}')
    for key in duplicates:
        sources.pop(key)
    return tuple(sources.values()), issues


SOURCES, ISSUES = load()


def settings(path=None):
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
    return data


def catalog(data):
    custom = data.get('custom', [])
    if not isinstance(custom, list) or len(custom) > 200:
        raise ValueError('自定义来源数量无效')
    hosts = {s.provider: s.hosts for s in SOURCES}
    result = []
    used = {s.key for s in SOURCES}
    for row in custom:
        if not isinstance(row, dict) or not isinstance(row.get('provider'), str) or row['provider'] not in hosts:
            raise ValueError('请选择已安装平台')
        item = row.copy()
        provider = item.pop('provider')
        source = parse_source(item, provider, hosts[provider])
        if source.key in used or len(source.url) > 2048:
            raise ValueError('编号重复或地址过长')
        used.add(source.key)
        result.append(source)
    return (*result, *SOURCES)


def available(path=None, sources=None, chat=True):
    data = settings(path)
    if not data or not data['enabled']:
        return ()
    try:
        pool = catalog(data) if sources is None else sources
    except ValueError:
        return ()
    disabled = data.get('disabled_providers', [])
    return tuple(s for s in pool if s.key in data['sources'] and s.provider not in disabled
                 and categories.enabled(data, s.key)
                 and (not chat or s.key not in data.get('no_chat', [])))


def allowed(path=None, sources=None):
    return {s.key for s in available(path, sources)}

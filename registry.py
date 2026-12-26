import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent
SETTINGS = ROOT / 'settings.json'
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
    if theme not in ('anime', 'moe') or shape not in ('landscape', 'portrait'):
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


def load(directory=ROOT / 'packs'):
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


def allowed(path=SETTINGS, sources=SOURCES):
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        data = {'enabled': True, 'sources': list(DEFAULT)}
    except (OSError, ValueError, RecursionError):
        return set()
    if not isinstance(data, dict) or data.get('enabled') is not True:
        return set()
    keys, disabled = data.get('sources'), data.get('disabled_providers', [])
    if not strings(keys) or not strings(disabled):
        return set()
    return set(keys).intersection(s.key for s in sources if s.provider not in disabled)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    active = allowed()
    for item in SOURCES:
        print(item.key, '启用' if item.key in active else '停用')
    for issue in ISSUES:
        print(issue)
    if args.check and (ISSUES or not DEFAULT.issubset(s.key for s in SOURCES)):
        raise SystemExit(1)

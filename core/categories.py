import json
from pathlib import Path
from uuid import uuid4

PRESETS = json.loads((Path(__file__).resolve().parents[1] / 'data/config/nexus/categories.json').read_text(encoding='utf8'))


def names(data):
    return {**PRESETS['names'], **data.get('category_names', {})}


def group(data, key, kind='image'):
    return data.get('membership', {}).get(key, PRESETS['legacy'].get(kind, 'other'))


def enabled(data, key, kind='image'):
    return group(data, key, kind) not in data.get('disabled_categories', [])


def change(data, action, key, value):
    current = names(data)
    if action == 'category_add':
        key = 'c_' + uuid4().hex[:16]
    elif key not in current:
        raise ValueError('找不到分类')
    disabled = set(data.get('disabled_categories', []))
    if action in ('category_add', 'category_rename'):
        name = ' '.join(value.split()) if isinstance(value, str) else ''
        if not 1 <= len(name) <= 24 or any(v.casefold() == name.casefold() for k, v in current.items() if k != key):
            raise ValueError('分类名称需为 1 至 24 个字符且不能重复')
        data.setdefault('category_names', {})[key] = name
    elif action == 'category_default':
        data['default_category'] = key
    elif action == 'category_switch' and type(value) is bool:
        (disabled.discard if value else disabled.add)(key)
    elif action == 'category_delete' and key not in PRESETS['names']:
        del data['category_names'][key]
        disabled.discard(key)
        if data.get('default_category') == key:
            data['default_category'] = 'other'
        for source, category in data.get('membership', {}).items():
            if category == key:
                data['membership'][source] = 'other'
    else:
        raise ValueError('不能执行此分类操作')
    data['disabled_categories'] = sorted(disabled)
    return key


def assign(data, key, category):
    if category not in names(data):
        raise ValueError('分类不存在')
    data.setdefault('membership', {})[key] = category

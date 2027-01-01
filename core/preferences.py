import json
import os
from tempfile import NamedTemporaryFile
from threading import Lock

from . import registry

LOCK = Lock()
OPTIONS = {
    'skin': {'glass','blueprint','candy','retro','diner','deepsea','swiss','postal','ink','anime','guofeng'},
    'theme': {'light','dark','system'},
    'kind': {'','image','text','json','card','link','video'},
    'scope': {'','隔离中','待许可','已授权','仅测试','已停用'},
}


def validate(data):
    if not isinstance(data, dict) or set(data) != set(OPTIONS) | {'tab','category'}:
        raise ValueError('偏好字段不完整')
    if any(not isinstance(data[k], str) or data[k] not in values for k, values in OPTIONS.items()):
        raise ValueError('不支持的界面偏好')
    if type(data['tab']) is not int or not 0 <= data['tab'] <= 6:
        raise ValueError('页面编号错误')
    if not isinstance(data['category'], str) or (data['category'] and not registry.ID.fullmatch(data['category'])):
        raise ValueError('分类编号错误')
    return data


def load():
    try:
        return validate(json.loads(registry.SETTINGS.with_name('ui.json').read_text(encoding='utf8')))
    except (OSError, ValueError, RecursionError):
        return {}


def save(values):
    raw = json.dumps(validate(values), ensure_ascii=False)
    path = registry.SETTINGS.with_name('ui.json')
    with LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with NamedTemporaryFile('w', encoding='utf8', dir=path.parent, suffix='.tmp', delete=False) as tmp:
                tmp.write(raw)
            os.replace(tmp.name, path)
        finally:
            if tmp and os.path.exists(tmp.name):
                os.unlink(tmp.name)
    return {'saved': True}

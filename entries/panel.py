import asyncio
import base64
from io import BytesIO

from PIL import Image

from ..core import management, registry
from .services import invoke
from ..capabilities.wallpaper.service import fetch, normalize


def preview(key):
    source = next((s for s in registry.available(chat=False) if s.key == key), None)
    if not source:
        raise ValueError('该源未启用，请检查总开关、平台和单源。')
    data = normalize(fetch(source, scope='test'), source.shape)
    with Image.open(BytesIO(data)) as img:
        size = f'{img.width} × {img.height}'
        img.thumbnail((360, 240))
        out = BytesIO()
        img.save(out, 'JPEG', quality=74)
    return {'image': base64.b64encode(out.getvalue()).decode(), 'size': size}


async def dispatch(revision, change):
    try:
        if not change:
            return management.snapshot()
        if change.get('action') == 'test':
            if any(r['id'] == change['id'] for r in (registry.settings() or {}).get('services', [])):
                return await invoke(change['id'], change.get('value', ''))
            return await asyncio.wait_for(asyncio.to_thread(preview, change['id']), 12)
        return management.update(revision, change)
    except PermissionError:
        return {'error': '未取得本机许可或审计库不可用。'}
    except (KeyError, TypeError, AttributeError):
        return {'error': '请检查输入字段。'}
    except ValueError as exc:
        return {'error': str(exc)[:120]}
    except Exception:
        return {'error': '操作失败，请检查网络与文件权限；编辑失败时请刷新核对许可。'}

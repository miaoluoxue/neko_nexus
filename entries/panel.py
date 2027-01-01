import logging
import asyncio
import base64

from ..core import preferences, management, registry, integrations, security
from .services import invoke
from ..sandbox import channel
from ..capabilities.wallpaper.service import fetch, normalize


def preview(key):
    source = next((s for s in registry.available(chat=False) if s.key == key), None)
    if not source:
        raise ValueError('该源未启用，请检查总开关、平台和单源。')
    data = normalize(fetch(source, scope='test'), source.shape, True)
    return {'image': base64.b64encode(data).decode()}


@security.bind_mode
async def dispatch(revision, change):
    try:
        if not change:
            return management.snapshot()
        if change.get('action') == 'preferences':
            return preferences.save(change['value'])
        if change.get('action') == 'test':
            row = next((r for r in management.snapshot()['rows'] if r['id'] == change['id']), None)
            if not row or row['quarantine'] or row['review']['problems']:
                raise ValueError('接口不存在、已隔离或配置不可用，请查看审查详情。')
            if not channel.DIRECT.get():
                channel.session()
            if any(r['id'] == change['id'] for r in integrations.active(registry.settings(), False)):
                return await invoke(change['id'], change.get('value', ''))
            return await asyncio.wait_for(asyncio.to_thread(preview, change['id']), 12)
        return management.update(revision, change)
    except ConnectionError:
        if channel.DIRECT.get():
            return {'error': '无法连接接口，请检查网络和服务状态。'}
        return {'error': '隔离控制器或出口未就绪，已停止。'}
    except PermissionError:
        if channel.DIRECT.get():
            return {'error': '接口未开启或配置已变化，请刷新后重试。'}
        return {'error': '未取得本机许可或审计库不可用。'}
    except (KeyError, TypeError, AttributeError):
        return {'error': '请检查输入字段。'}
    except ValueError as exc:
        return {'error': str(exc)[:120]}
    except Exception as exc:
        key = change.get('id') if isinstance(change, dict) else None
        safe = key if isinstance(key, str) and registry.ID.fullmatch(key) else '-'
        logging.getLogger(__name__).warning('面板失败 id=%s type=%s', safe, type(exc).__name__)
        return {'error': '操作失败，请检查网络与文件权限；编辑失败时请刷新核对许可。'}

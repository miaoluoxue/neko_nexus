import asyncio
import inspect
import time
from contextvars import ContextVar

from ..sandbox import channel

DEADLINE = ContextVar('nexus_image_deadline', default=None)


def remaining():
    deadline = DEADLINE.get()
    return float('inf') if deadline is None else deadline - time.monotonic()


async def deliver(push, images, target, *, still_allowed=None):
    try:
        parts = []
        ctx = getattr(getattr(push, '__self__', None), 'ctx', None)
        upload = getattr(getattr(ctx, 'images', None), 'upload', None)
        large = sum(map(len, images)) > 360000
        for image in images:
            if large and callable(upload):
                timeout = min(4.0, remaining())
                if timeout <= 0:
                    return 'rejected'
                part = await asyncio.wait_for(upload(image, timeout=timeout), timeout)
                if not isinstance(part, dict) or part.get('type') != 'image':
                    return 'rejected'
                parts.append(part)
            else:
                parts.append({'type': 'image', 'data': image, 'mime': 'image/jpeg'})
    except Exception:
        return 'rejected'

    # 上传期间控制器可能切换，推送前再核对绑定。
    if channel.BOUND.get() is not None:
        channel.session()
    if still_allowed is not None and not still_allowed():
        return 'rejected'
    if remaining() <= 0:
        return 'rejected'
    try:
        result = push(source='neko_nexus', target_lanlan=target,
                      visibility=['chat'], ai_behavior='blind', parts=parts)
        if inspect.isawaitable(result):
            result = await asyncio.wait_for(result, remaining() if DEADLINE.get() is not None else None)
        flags = [result.get(k) if isinstance(result, dict) else getattr(result, k, None)
                 for k in ('ok', 'accepted', 'submitted')]
        if False in flags:
            return 'rejected'
        return 'submitted' if flags[-1] is True else 'unknown'
    except Exception:
        return 'unknown'

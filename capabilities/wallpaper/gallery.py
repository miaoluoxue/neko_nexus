import asyncio
import time

from ...adapters.chat import DEADLINE, deliver, remaining
from ...core.registry import available
from ...core import security
from ...sandbox import channel
from .service import resolve


def allowed():
    return {s.key for s in available() if security.permitted(s.key, security.fingerprint(s), 'chat', False)}


@security.bind_mode
async def share_batch(push, theme, shape, target, count):
    if channel.DIRECT.get():
        try:
            return await collect(push, theme, shape, target, count)
        except ConnectionError:
            return 'fetch_failed', 0
    try:
        session = channel.session()
    except ConnectionError:
        return 'offline', 0
    bound = channel.BOUND.set(session)
    try:
        return await collect(push, theme, shape, target, count)
    except ConnectionError:
        return 'offline', 0
    finally:
        channel.BOUND.reset(bound)


async def collect(push, theme, shape, target, count):
    token = DEADLINE.set(time.monotonic() + 12)
    try:
        return await _collect(push, theme, shape, target, count)
    finally:
        DEADLINE.reset(token)


async def _collect(push, theme, shape, target, count):
    found = {}
    budget = 5 * 1024 * 1024
    failure = 'invalid_image'
    for _ in range(count + int(count > 1)):
        try:
            timeout = remaining()
            if timeout <= 0:
                return 'fetch_failed', 0
            key, image = await asyncio.wait_for(asyncio.to_thread(resolve, theme, shape), timeout)
        except asyncio.TimeoutError:
            return 'fetch_failed', 0
        if image is None:
            failure = key
            break
        if image not in found and len(image) <= budget:
            found[image] = key
            budget -= len(image)
        if len(found) == count:
            break
    if not found:
        return failure, 0
    # 发送前按来源复查开关，整组只提交一次。
    active = allowed()
    images = [data for data, key in found.items() if key in active]
    if not images:
        return 'unavailable', 0
    if not channel.DIRECT.get():
        channel.session()
    selected = {found[image] for image in images}
    status = await deliver(push, images, target, still_allowed=lambda: selected <= allowed())
    return status, len(images) if status == 'submitted' else 0

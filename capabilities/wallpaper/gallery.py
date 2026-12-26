import asyncio

from ...adapters.chat import deliver
from ...core.registry import available
from ...core import security
from ...sandbox import channel
from .service import resolve


def allowed():
    return {s.key for s in available() if security.permitted(s.key, security.fingerprint(s), 'chat', False)}


async def share_batch(push, theme, shape, target, count):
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
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 12
    found = {}
    budget = 5 * 1024 * 1024
    failure = 'invalid_image'
    for _ in range(count + int(count > 1)):
        try:
            remaining = deadline - loop.time()
            key, image = await asyncio.wait_for(asyncio.to_thread(resolve, theme, shape), remaining)
        except asyncio.TimeoutError:
            failure = 'fetch_failed'
            break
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
    channel.session()
    status = await deliver(push, images, target)
    return status, len(images) if status == 'submitted' else 0

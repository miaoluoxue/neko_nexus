import logging
import asyncio
import base64
import time

from ..core import discovery
from ..core import integrations as api, registry as reg, security, companion
from ..adapters.public_api import execute, EXPIRES
from ..sandbox import channel
from ..adapters.chat import deliver, DEADLINE
from ..capabilities.wallpaper.service import normalize


def discover(keyword):
    return discovery.lookup(keyword)


def adapt(row, host, value, test):
    scope = 'test' if test else 'chat'
    digest = security.fingerprint(row, host)

    def check():
        security.require(row['id'], digest, scope)

    data = execute(row, host, value, check)
    if row['kind'] != 'image':
        return data
    image = normalize(data, 'any', test)
    return base64.b64encode(image).decode() if test else image


async def invoke(name, value='', push=None, target=None, scene='general'):
    if scene == 'listen':
        return {'summary': companion.LISTEN}
    test = push is None
    data = reg.settings()
    start = time.monotonic()
    rows = [r for r in api.active(data, not test) if r['id' if test else 'capability'] == name]
    attempts = 0
    for row in rows:
        if attempts >= 3 or time.monotonic() - start >= 12:
            break
        scope = 'test' if test else 'chat'
        if not security.permitted(row['id'], security.fingerprint(row, api.platforms(data)[row['provider']]), scope, False):
            security.permitted(row['id'], security.fingerprint(row, api.platforms(data)[row['provider']]), scope)
            continue
        if not test and row['input'] and not value.strip():
            needed = '城市' if companion.is_weather(row) else '查询对象'
            needed = row.get('hint') or needed
            return {'summary': f'尚未查询。先看上下文里是否明确了{needed}；若没有，顺着话题只问{needed}，不索取隐私。'}
        attempts += 1
        if row not in api.active(reg.settings(), not test):
            continue
        stamp = time.monotonic()
        deadline = EXPIRES.set(start + 12)
        delivery = DEADLINE.set(start + 12)
        status = '失败'
        try:
            host = api.platforms(data)[row['provider']]
            bound = channel.BOUND.set(channel.session())
            try:
                result = await asyncio.wait_for(asyncio.to_thread(adapt, row, host, value, test), 12 - (stamp-start))
                channel.session()
            finally:
                channel.BOUND.reset(bound)
            if not security.permitted(row['id'], security.fingerprint(row, host), 'test' if test else 'chat', False):
                break
            if row not in api.active(reg.settings(), not test):
                break
            if row['kind'] == 'image' and not test:
                status = await deliver(push, [result], target)
                return {'summary': '图片已提交，请勿描述画面。' if status == 'submitted' else '未确认图片交付，不要重试。'}
            status = '成功'
            if test:
                return {'image' if row['kind'] == 'image' else 'output': result}
            return {'summary': companion.response(row, result, scene)}
        except PermissionError as exc:
            logging.getLogger(__name__).warning('调用受限 id=%s type=%s', row['id'], type(exc).__name__)
            if str(exc) == '动态输入未获许可':
                status = '输入未授权'
                return {'error' if test else 'summary': '查询值不在本机允许列表，未发送。'}
            status = '隔离'
            continue
        except Exception as exc:
            logging.getLogger(__name__).warning('接口失败 id=%s type=%s', row['id'], type(exc).__name__)
            if isinstance(exc, (ConnectionError, TimeoutError)):
                return {'error' if test else 'summary': '隔离服务或网络不可用，未取得结果。'}
            if row['method'] == 'POST' or time.monotonic() - start >= 12:
                break
        finally:
            DEADLINE.reset(delivery)
            EXPIRES.reset(deadline)
            api.record(row['id'], '测试' if test else '聊天', status, round((time.monotonic()-stamp)*1000))
    if not test:
        return {'summary': companion.UNAVAILABLE}
    return {'error': '没有可用来源或适配失败，请检查开关、授权、输入与响应字段。'}

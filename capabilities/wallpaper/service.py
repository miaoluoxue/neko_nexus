from http.client import HTTPException
from ...sandbox import channel

from ...core import security
from ...core.registry import SOURCES as SOURCES, allowed, available
from ...adapters.chat import remaining
from ...adapters.public_api import GUARD
from ...adapters.transport import download, request


def fetch(source, get=request, scope='chat'):
    digest = security.fingerprint(source)

    def guarded(url):
        security.require(source.key, digest, scope)
        # 下载线程可能在外层等待超时后继续运行。
        if remaining() <= 0:
            raise TimeoutError
        return get(url)

    token = GUARD.set(lambda: security.require(source.key, digest, scope))
    try:
        return download(source.url, source.field, source.hosts, guarded)
    finally:
        GUARD.reset(token)


def normalize(raw, shape, preview=False):
    return channel.process('preview' if preview else 'image', raw, shape=shape)


def resolve(theme, shape, get=request, config=None):
    failure = 'unavailable'
    sources = available(config)
    if shape == 'any':
        sources = sorted(sources, key=lambda s: s.shape != 'auto')
    for source in sources:
        if source.key not in allowed(config) or theme != source.theme or shape not in ('any', source.shape):
            continue
        if remaining() <= 0:
            return 'fetch_failed', None
        try:
            raw = fetch(source, get)
        except ConnectionError:
            raise
        except PermissionError:
            failure = 'quarantine'
            continue
        except (OSError, HTTPException, ValueError, RecursionError):
            failure = 'fetch_failed'
            continue
        if remaining() <= 0:
            return 'fetch_failed', None
        try:
            image = normalize(raw, source.shape)
            if security.permitted(source.key, security.fingerprint(source), 'chat', False):
                return source.key, image
            failure = 'quarantine'
        except ConnectionError:
            raise
        except (OSError, ValueError, SyntaxError):
            failure = 'invalid_image'
    return failure, None

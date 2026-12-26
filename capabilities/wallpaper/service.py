from http.client import HTTPException
from io import BytesIO

from PIL import Image, ImageOps

from ...core import security
from ...core.registry import SOURCES, allowed, available
from ...adapters.transport import download, request


def fetch(source, get=request, scope='chat'):
    digest = security.fingerprint(source)

    def guarded(url):
        security.require(source.key, digest, scope)
        return get(url)

    return download(source.url, source.field, source.hosts, guarded)


def normalize(raw, shape):
    with Image.open(BytesIO(raw), formats=['JPEG', 'PNG', 'WEBP']) as image:
        if image.width * image.height > 16_000_000:
            raise ValueError('图片过大')
        view = ImageOps.exif_transpose(image)
        if shape == 'portrait' and view.width >= view.height:
            raise ValueError('不是竖图')
        if shape == 'landscape' and view.width <= view.height:
            raise ValueError('不是横图')
        view.thumbnail((2048, 2048))
        out = BytesIO()
        view.convert('RGB').save(out, 'JPEG', quality=86)
        return out.getvalue()


def resolve(theme, shape, get=request, config=None):
    failure = 'unavailable'
    for source in available(config):
        if source.key not in allowed(config) or theme != source.theme or shape not in ('any', source.shape):
            continue
        try:
            raw = fetch(source, get)
        except PermissionError:
            failure = 'quarantine'
            continue
        except (OSError, HTTPException, ValueError, RecursionError):
            failure = 'fetch_failed'
            continue
        try:
            image = normalize(raw, source.shape)
            if security.permitted(source.key, security.fingerprint(source), 'chat', False):
                return source.key, image
            failure = 'quarantine'
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            failure = 'invalid_image'
    return failure, None

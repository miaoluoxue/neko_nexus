import json
from dataclasses import dataclass
from http.client import HTTPException
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from .transport import LIMIT, download, request


@dataclass(frozen=True)
class Source:
    key: str
    theme: str
    shape: str
    url: str
    field: tuple[str, ...] = ()
    hosts: tuple[str, ...] = ('t.alcy.cc', 'img.alcy.cc')


SOURCES = (
    Source('alcy_pc', 'anime', 'landscape', 'https://t.alcy.cc/pc'),
    Source('alcy_mp', 'anime', 'portrait', 'https://t.alcy.cc/mp'),
    Source('alcy_moe', 'moe', 'landscape', 'https://t.alcy.cc/moe'),
)
SETTINGS = Path(__file__).with_name('settings.json')


def allowed(path=SETTINGS):
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return {s.key for s in SOURCES}
    except (OSError, ValueError, RecursionError):
        return set()
    if not isinstance(data, dict) or data.get('enabled') is not True:
        return set()
    keys = data.get('sources')
    return {k for k in keys if isinstance(k, str)} if isinstance(keys, list) else set()


def fetch(source, get=request):
    return download(source.url, source.field, source.hosts, get)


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


def resolve(theme, shape, get=request, config=SETTINGS):
    failure = 'unavailable'
    for source in SOURCES:
        if source.key not in allowed(config) or theme != source.theme or shape not in ('any', source.shape):
            continue
        try:
            raw = fetch(source, get)
        except (OSError, HTTPException, ValueError, RecursionError):
            failure = 'fetch_failed'
            continue
        try:
            return source.key, normalize(raw, source.shape)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            failure = 'invalid_image'
    return failure, None

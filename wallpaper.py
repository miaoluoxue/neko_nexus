import json
from dataclasses import dataclass
from http.client import HTTPSConnection, HTTPException
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from PIL import Image, ImageOps


@dataclass(frozen=True)
class Source:
    key: str
    theme: str
    shape: str
    url: str
    field: tuple[str, ...] = ()


SOURCES = (
    Source('alcy_pc', 'anime', 'landscape', 'https://t.alcy.cc/pc'),
    Source('alcy_mp', 'anime', 'portrait', 'https://t.alcy.cc/mp'),
    Source('alcy_moe', 'moe', 'landscape', 'https://t.alcy.cc/moe'),
)
SETTINGS = Path(__file__).with_name('settings.json')
LIMIT = 8 * 1024 * 1024


def allowed(path=SETTINGS):
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return {s.key for s in SOURCES}
    except (OSError, ValueError):
        return set()
    if not isinstance(data, dict) or data.get('enabled') is not True:
        return set()
    keys = data.get('sources')
    return {k for k in keys if isinstance(k, str)} if isinstance(keys, list) else set()


def request(url):
    parts = urlsplit(url)
    conn = HTTPSConnection(parts.hostname, timeout=4)
    try:
        conn.request('GET', (parts.path or '/') + ('?' + parts.query if parts.query else ''))
        response = conn.getresponse()
        if response.status in {301, 302, 303, 307, 308}:
            return response.getheader('Location') or '', b''
        if response.status != 200:
            raise ValueError('接口未返回资源')
        return '', response.read(LIMIT + 1)
    finally:
        conn.close()


def fetch(source, get=request):
    url, field = source.url, source.field
    for _ in range(4):
        # 每次跳转都重新检查目标域名。
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.netloc not in {'t.alcy.cc', 'img.alcy.cc'}:
            raise ValueError('来源未获准')
        location, body = get(url)
        if location:
            url = urljoin(url, location)
            continue
        if not body or len(body) > LIMIT:
            raise ValueError('资源大小异常')
        if not field:
            return body
        if len(body) > 65536:
            raise ValueError('描述过长')
        value = json.loads(body)
        for key in field:
            value = value.get(key) if isinstance(value, dict) else None
        if not isinstance(value, str) or not value:
            raise ValueError('缺少图片地址')
        url, field = urljoin(url, value), ()
    raise ValueError('跳转过多')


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
    active = allowed(config)
    failure = 'unavailable'
    for source in SOURCES:
        if source.key not in active or theme != source.theme or shape not in ('any', source.shape):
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

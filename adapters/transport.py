import json
from .public_api import send
from urllib.parse import urljoin, urlsplit

LIMIT = 8 * 1024 * 1024


def request(url):
    parts = urlsplit(url)
    path = (parts.path or '/') + ('?' + parts.query if parts.query else '')
    return send(parts.hostname, path, 'GET', {}, LIMIT, redirects=True)


def download(url, field, hosts, get=request):
    for _ in range(4):
        # 每次跳转都重新检查目标域名。
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.netloc not in hosts:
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

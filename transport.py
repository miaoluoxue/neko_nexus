import json
from http.client import HTTPSConnection
from urllib.parse import urljoin, urlsplit

LIMIT = 8 * 1024 * 1024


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

import json
import ssl
from http.client import HTTPSConnection
from urllib.parse import urlencode, urlsplit

from ..core.registry import HOST
from ..sandbox import channel


def connection(host):
    if not HOST.fullmatch(host):
        raise ValueError('目标域名无效')
    token, port = channel.session()
    conn = HTTPSConnection('127.0.0.1', port, timeout=4, context=ssl.create_default_context())
    conn.set_tunnel(host, port=443)
    return conn, token


def send(host, path, method, params, limit, redirects=False):
    body = None
    headers = {'Accept-Encoding': 'identity'}
    if method == 'GET' and params:
        path += '?' + urlencode(params)
    elif method == 'POST':
        body = json.dumps(params, allow_nan=False).encode()
        headers['Content-Type'] = 'application/json'
    conn, token = connection(host)
    try:
        conn.connect()
        if channel.session()[0] != token:
            raise ConnectionError('控制器已停止')
        conn.request(method, path, body, headers)
        response = conn.getresponse()
        if redirects and response.status in (301, 302, 303, 307, 308):
            return response.getheader('Location') or '', b''
        if response.status != 200:
            raise ValueError('接口未返回成功响应')
        data = response.read(limit + 1)
        if not data or len(data) > limit:
            raise ValueError('响应为空或超限')
        if channel.session()[0] != token:
            raise ConnectionError('控制器已停止')
        return ('', data) if redirects else data
    finally:
        conn.close()


def execute(row, host, value, check):
    params = dict(row['query'])
    if row['input']:
        if not isinstance(value, str) or not value.strip() or len(value) > 500:
            raise ValueError('缺少输入或输入过长')
        params[row['input']] = value.strip()
    kind = row['kind']
    if kind in ('video', 'link'):
        raise ValueError('隔离模式不交付外链')
    check()
    raw = send(host, row['path'], row['method'], params, 8388608 if kind == 'image' else 262144)
    if kind == 'image' and not row['field']:
        return raw
    field = row['field'].split('.') if row['field'] else ()
    if kind != 'image':
        return channel.process(kind, raw, field)
    text = channel.process('address', raw, field)
    parts = urlsplit(text)
    if parts.scheme != 'https' or parts.netloc != host:
        raise ValueError('图片必须来自同一平台')
    check()
    return send(host, (parts.path or '/') + ('?' + parts.query if parts.query else ''), 'GET', {}, 8388608)

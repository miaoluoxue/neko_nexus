import ipaddress
import json
import socket
import ssl
from http.client import HTTPSConnection
from urllib.parse import urlencode, urlsplit

from ..core.registry import HOST


def public_socket(host):
    if not HOST.fullmatch(host):
        raise ValueError('平台域名错误')
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    for addr in addresses:
        ip = ipaddress.ip_address(addr[4][0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified
                or ip.is_loopback or ip.is_link_local or getattr(ip, 'ipv4_mapped', None)
                or getattr(ip, 'sixtofour', None) or getattr(ip, 'teredo', None)):
            raise ValueError('仅允许公网地址')
    return socket.create_connection((addresses[0][4][0], 443), timeout=4)


def send(host, path, method, params, limit, redirects=False):
    body = None
    headers = {'Accept-Encoding': 'identity'}
    if method == 'GET' and params:
        path += '?' + urlencode(params)
    elif method == 'POST':
        body = json.dumps(params, allow_nan=False).encode()
        headers['Content-Type'] = 'application/json'
    conn = HTTPSConnection(host, timeout=4)
    try:
        # 固定已校验的公网地址，同时保留域名证书验证。
        context = ssl.create_default_context()
        with public_socket(host) as sock:
            conn.sock = context.wrap_socket(sock, server_hostname=host)
            conn.request(method, path, body, headers)
            response = conn.getresponse()
            if redirects and response.status in (301, 302, 303, 307, 308):
                return response.getheader('Location') or '', b''
            if response.status != 200:
                raise ValueError('未返回成功响应')
            data = response.read(limit + 1)
            if not data or len(data) > limit:
                raise ValueError('响应为空或超限')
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
    check()
    raw = send(host, row['path'], row['method'], params, 8388608 if kind == 'image' else 262144)
    if kind == 'image' and not row['field']:
        return raw
    if row['field'] or kind == 'json':
        result = json.loads(raw)
        if row['field']:
            for key in row['field'].split('.'):
                result = result[int(key)] if isinstance(result, list) else result[key]
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        if result is None:
            raise ValueError('未取得字段')
    else:
        text = raw.decode('utf-8-sig').strip()
    if not text.strip() or text.lstrip().startswith('<'):
        raise ValueError('不是有效响应')
    if kind in ('video', 'link', 'image'):
        parts = urlsplit(text)
        if parts.scheme != 'https' or not HOST.fullmatch(parts.netloc) or any(c.isspace() for c in text) or len(text) > 2048:
            raise ValueError('资源地址无效')
        if kind == 'image':
            if parts.netloc != host:
                raise ValueError('图片必须来自同一平台')
            check()
            return send(host, (parts.path or '/') + ('?' + parts.query if parts.query else ''), 'GET', {}, 8388608)
    return text[:2400]

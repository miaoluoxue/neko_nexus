import json
import time
from contextvars import ContextVar
import ssl
import socket
import ipaddress
import secrets
from ..core import traffic
from http.client import HTTPSConnection
from urllib.parse import urlencode, urlsplit, urljoin

from ..core import companion
from .chat import remaining
from ..sandbox import channel


EXPIRES = ContextVar('service_expiry', default=None)
GUARD = ContextVar('direct_guard', default=None)


def public_connection(host):
    if not traffic.valid_host(host):
        raise ValueError('目标域名无效')
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses:
        raise ValueError('域名无可用地址')
    for candidate in addresses:
        ip = ipaddress.ip_address(candidate[4][0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_link_local or ip.is_loopback:
            raise ValueError('只允许公网地址')
    # 固定已校验的地址，TLS 仍使用原域名校验证书。
    address = next((a[4][0] for a in addresses if a[0] == socket.AF_INET), addresses[0][4][0])
    conn = HTTPSConnection(host, timeout=4, context=ssl.create_default_context())
    conn._create_connection = lambda target, timeout, source: socket.create_connection((address, 443), timeout, source)
    return conn


def check_time():
    deadline = EXPIRES.get()
    if (deadline is not None and time.monotonic() >= deadline) or remaining() <= 0:
        raise TimeoutError('调用期限已过')


def connection(host):
    if not traffic.valid_host(host):
        raise ValueError('目标域名无效')
    token, port = channel.session()
    conn = HTTPSConnection('127.0.0.1', port, timeout=4, context=ssl.create_default_context())
    conn.set_tunnel(host, port=443)
    return conn, token


def verify_exit():
    policy = traffic.policy()
    nonce = secrets.token_hex(16)
    conn, token = connection(policy['probe'])
    try:
        conn.request('GET', '/nexus-ip?nonce=' + nonce, headers={'Cache-Control': 'no-store'})
        body = traffic.inbound(conn.getresponse(), 512, 'json')
        info = json.loads(body, object_pairs_hook=traffic.unique)
        if not isinstance(info, dict) or set(info) != {'ip', 'nonce'} or info['nonce'] != nonce:
            raise ConnectionError('出口响应无效')
        if not isinstance(info['ip'], str) or ipaddress.ip_address(info['ip']) != ipaddress.ip_address(policy['expected']):
            raise ConnectionError('出口地址不符')
        if channel.session()[0] != token or policy != traffic.policy():
            raise ConnectionError('出口配置变化')
        return token
    finally:
        conn.close()


def send(host, path, method, params, limit, redirects=False, kind='text', fixed=False, trial=None):
    check_time()
    traffic.outbound(path, params, fixed=fixed, media=redirects or kind=='image')
    revision = traffic.revision()
    direct = channel.DIRECT.get()
    guard = GUARD.get()
    if direct:
        if not guard or trial is not None:
            raise PermissionError('缺少接口开关检查')
        guard()
    else:
        verified = verify_exit()
    body = None
    headers = {'Accept-Encoding': 'identity', 'User-Agent':'NekoNexus/0.15'}
    if method == 'GET' and params:
        path += '?' + urlencode({k: str(v).lower() if type(v) is bool else v for k,v in params.items()})
    elif method == 'POST':
        body = json.dumps(params, allow_nan=False).encode()
        headers['Content-Type'] = 'application/json'
    if direct:
        conn = public_connection(host)
    else:
        conn, token = connection(host)

    def recheck():
        if direct:
            guard()
        elif channel.session()[0] != token or revision == 'offline' or traffic.revision() != revision:
            raise ConnectionError('控制器或策略已变更')

    try:
        if not direct and token != verified:
            raise ConnectionError('隧道已切换')
        conn.connect()
        recheck()
        check_time()
        if trial is not None and not trial():
            raise PermissionError('单次请求已失效')
        conn.request(method, path, body, headers)
        response = conn.getresponse()
        if redirects and response.status in (301, 302, 303, 307, 308):
            return response.getheader('Location') or '', b''
        data = traffic.inbound(response, limit, kind)
        recheck()
        return ('', data) if redirects else data
    finally:
        conn.close()


def media_get(host, path, params, check, kind):
    # 仅首次提交配置参数，跳转后使用服务端给出的同域路径。
    for hop in range(4):
        check()
        limit = 3 * 1024 * 1024 if kind == 'video' else 8388608
        location, body = send(host, path, 'GET', params, limit, redirects=True,
                              kind=kind, fixed=hop == 0)
        if not location:
            if not body:
                raise ValueError('未返回媒体内容')
            return body
        dest = urlsplit(urljoin('https://' + host + path, location))
        if dest.scheme != 'https' or dest.netloc != host:
            raise ValueError('媒体跳转超出当前平台')
        path = (dest.path or '/') + ('?' + dest.query if dest.query else '')
        params = {}
    raise ValueError('媒体跳转过多')


def execute(row, host, value, check):
    params = dict(row['query'])
    if row['input']:
        if not isinstance(value, str) or not value.strip() or len(value) > 500:
            raise ValueError('缺少输入或输入过长')
        if channel.DIRECT.get() and len(value.strip()) > 80:
            raise ValueError('查询值过长')
        if not channel.DIRECT.get() and value.strip() not in traffic.policy().get('inputs', {}).get(row['id'], []):
            raise PermissionError('动态输入未获许可')
        traffic.outbound('/', {row['input']: value.strip()})
        params[row['input']] = value.strip()
    kind = row['kind']
    if kind == 'link':
        raise ValueError('隔离模式不交付外链')
    if kind == 'video' and row['method'] != 'GET':
        raise ValueError('视频仅支持 GET')
    if kind in ('image','video') and not row['field'] and row['method'] == 'GET':
        return media_get(host, row['path'], params, check, kind)
    check()
    expected = 'json' if row['field'] or kind == 'card' else kind
    raw = send(host, row['path'], row['method'], params, 8388608 if expected == 'image' else 262144, kind=expected, fixed=True)
    if kind == 'image' and not row['field']:
        return raw
    field = row['field'].split('.') if row['field'] else ()
    if kind == 'card':
        paths = [col['path'] for col in row['columns']]
        return channel.process('card', raw, field, [paths, row['limit']])
    if kind not in ('image','video'):
        if companion.is_weather(row):
            kind = 'weather' if kind == 'json' or field else 'weather_text'
        return channel.process(kind, raw, field)
    text = channel.process('address', raw, field)
    parts = urlsplit(text)
    if parts.scheme != 'https' or parts.netloc != host:
        raise ValueError('媒体必须来自同一平台')
    return media_get(host, (parts.path or '/') + ('?' + parts.query if parts.query else ''), {}, check, kind)

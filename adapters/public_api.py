import json
import time
from contextvars import ContextVar
import ssl
import ipaddress
import secrets
from ..core import traffic
from http.client import HTTPSConnection
from urllib.parse import urlencode, urlsplit

from ..core import companion
from .chat import remaining
from ..sandbox import channel


EXPIRES = ContextVar('service_expiry', default=None)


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
    verified = verify_exit()
    body = None
    headers = {'Accept-Encoding': 'identity', 'User-Agent':'NekoNexus/0.15'}
    if method == 'GET' and params:
        path += '?' + urlencode({k: str(v).lower() if type(v) is bool else v for k,v in params.items()})
    elif method == 'POST':
        body = json.dumps(params, allow_nan=False).encode()
        headers['Content-Type'] = 'application/json'
    conn, token = connection(host)
    try:
        if token != verified:
            raise ConnectionError('隧道已切换')
        conn.connect()
        if channel.session()[0] != token or revision == 'offline' or traffic.revision() != revision:
            raise ConnectionError('控制器或策略已变更')
        check_time()
        if trial is not None and not trial():
            raise PermissionError('单次请求已失效')
        conn.request(method, path, body, headers)
        response = conn.getresponse()
        if redirects and response.status in (301, 302, 303, 307, 308):
            return response.getheader('Location') or '', b''
        data = traffic.inbound(response, limit, 'wallpaper' if redirects and trial is None else kind)
        if channel.session()[0] != token or revision == 'offline' or traffic.revision() != revision:
            raise ConnectionError('控制器或策略已变更')
        return ('', data) if redirects else data
    finally:
        conn.close()


def execute(row, host, value, check):
    params = dict(row['query'])
    if row['input']:
        if not isinstance(value, str) or not value.strip() or len(value) > 500:
            raise ValueError('缺少输入或输入过长')
        choices = traffic.policy().get('inputs', {}).get(row['id'], [])
        if value.strip() not in choices:
            raise PermissionError('动态输入未获许可')
        traffic.outbound('/', {row['input']: value.strip()})
        params[row['input']] = value.strip()
    kind = row['kind']
    if kind in ('video', 'link'):
        raise ValueError('隔离模式不交付外链')
    check()
    expected = 'json' if row['field'] else kind
    raw = send(host, row['path'], row['method'], params, 8388608 if expected == 'image' else 262144, kind=expected, fixed=True)
    if kind == 'image' and not row['field']:
        return raw
    field = row['field'].split('.') if row['field'] else ()
    if kind != 'image':
        if companion.is_weather(row):
            kind = 'weather' if kind == 'json' or field else 'weather_text'
        return channel.process(kind, raw, field)
    text = channel.process('address', raw, field)
    parts = urlsplit(text)
    if parts.scheme != 'https' or parts.netloc != host:
        raise ValueError('图片必须来自同一平台')
    check()
    return send(host, (parts.path or '/') + ('?' + parts.query if parts.query else ''), 'GET', {}, 8388608, kind='image')

import hashlib
import ipaddress
import json
import re
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

POLICY = Path(__file__).resolve().parents[1] / 'data/user/security/egress.json'
SECRET = re.compile(r'authorization|password|secret|token|cookie|api[_-]?key|bearer\s|ghp_|github_pat_|private key|sk-[\w-]{12,}', re.I)
PRIVATE = re.compile(r'@|\d{7,}|[\x00-\x1f\x7f]|://|[\\]|(?:\d{1,3}\.){3}\d{1,3}')


def sensitive_name(name):
    return not isinstance(name, str) or bool(re.search(
        r'password|secret|token|cookie|authorization|apikey|(?:^|[_-])(?:key|auth|pwd|sid|session)(?:$|[_-])', name, re.I))


def valid_host(host):
    return (isinstance(host, str) and len(host) <= 253 and
            bool(re.fullmatch(r'(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}', host)) and
            not host.endswith(('.local', '.localhost', '.internal', '.invalid')))


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('字段重复')
    return dict(pairs)


def policy():
    try:
        with POLICY.open('rb') as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise ValueError
        value = json.loads(raw, object_pairs_hook=unique)
        probe = value['probe']
        ip = ipaddress.ip_address(value['expected'])
        if not isinstance(value['expected'], str) or not ip.is_global or ip.is_multicast or ip.is_reserved or '%' in value['expected']:
            raise ValueError
        if not valid_host(probe):
            raise ValueError
        inputs = value.get('inputs', {})
        if set(value) - {'probe','expected','inputs'} or not isinstance(inputs, dict):
            raise ValueError
        for values in inputs.values():
            if not isinstance(values, list) or not all(isinstance(v,str) and 0 < len(v) <= 80 for v in values):
                raise ValueError
        return value
    except (ValueError, KeyError, OSError, TypeError, RecursionError):
        raise PermissionError('出口策略缺失或无效') from None


def revision():
    try:
        return hashlib.sha256(json.dumps(policy(), sort_keys=True).encode()).hexdigest()
    except PermissionError:
        return 'offline'


def outbound(path, params, fixed=False, media=False):
    if not path.startswith('/') or path.startswith('//') or len(path) > 2048 or not path.isascii():
        raise ValueError('路径无效')
    parts = urlsplit(path)
    if parts.fragment or parts.netloc or '..' in unquote(parts.path):
        raise ValueError('路径无效')
    route = unquote(parts.path)
    if SECRET.search(route) or re.search(r'[\x00-\x1f\x7f%\\]|://', route) or (not media and PRIVATE.search(route)):
        raise ValueError('资源路径无效')
    for key, value in [*params.items(), *parse_qsl(parts.query, keep_blank_values=True)]:
        if sensitive_name(key) or PRIVATE.search(key):
            raise ValueError('不允许凭据')
        value = str(value)
        code = fixed and re.fullmatch(r'[0-9]{7,10}', value)
        if SECRET.search(value) or '%' in value or (not code and PRIVATE.search(value)):
            raise ValueError('外发内容未通过检查')


def inbound(response, limit, kind):
    if response.status != 200 or response.getheader('Content-Encoding', 'identity').lower() != 'identity':
        raise ValueError('状态或压缩类型不支持')
    media = response.getheader('Content-Type', '').split(';')[0].strip().lower()
    images = {'image/jpeg','image/png','image/webp'}
    valid = {'image': images, 'video': {'video/mp4'}, 'json': {'application/json'}, 'text': {'text/plain'},
             'wallpaper': images | {'application/json'}}
    if media not in valid[kind] or response.getheader('Content-Disposition'):
        raise ValueError('响应格式不符合预期')
    size = response.getheader('Content-Length')
    if size is not None and (not size.isdecimal() or not 0 < int(size) <= limit):
        raise ValueError('声明长度不合规')
    data = response.read(limit+1)
    if not data or len(data) > limit or (size is not None and len(data) != int(size)):
        raise ValueError('响应长度异常')
    if media in images:
        signature = {'image/jpeg':b'\xff\xd8\xff','image/png':b'\x89PNG\r\n\x1a\n','image/webp':b'RIFF'}[media]
        if not data.startswith(signature) or (media == 'image/webp' and data[8:12] != b'WEBP'):
            raise ValueError('图片类型不符')
    return data

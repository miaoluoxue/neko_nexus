import time
from urllib.parse import urlsplit

from . import public_api as net
from ..sandbox import channel


def observe(row, valid):
    if row.get('method', 'GET') != 'GET' or row.get('input') or row['review']['problems']:
        return '未执行：不是可审查的固定 GET'
    field = row.get('field', [])
    if isinstance(field, str):
        field = field.split('.') if field else []
    kind = row.get('kind', 'image')
    expected = 'json' if field or kind == 'card' else kind
    until = net.EXPIRES.set(time.monotonic() + 12)
    try:
        if not valid():
            return '未执行：配置或许可变化'
        raw = net.send(row['host'], row['path'], 'GET', row['query'],
                       8388608 if expected == 'image' else 262144,
                       redirects=True, kind=expected, fixed=True, trial=valid)
        location, body = raw
        if location:
            dest = urlsplit(location)
            if (dest.scheme and dest.scheme != 'https') or (dest.netloc and dest.netloc not in row.get('hosts', [row['host']])):
                return '拦截：越界跳转，未跟随'
            return '未完成：响应要求跳转，未跟随'
        if not valid():
            return '未完成：配置或会话变化'
        if kind == 'image' and field:
            address = channel.process('address', body, field)
            dest = urlsplit(address)
            if dest.netloc != row['host'] or dest.scheme != 'https':
                return '拦截：图片地址越界'
            return '未完成：图片需二次访问，未跟随'
        shape = row.get('shape','any')
        if kind == 'card':
            shape = [[c['path'] for c in row['columns']], row['limit']]
        output = channel.process(kind, body, field, shape)
        if not output or not valid():
            return '未完成：结果不可用'
        return '本次响应符合规则，非安全保证'
    except (ConnectionError, TimeoutError, PermissionError):
        return '未完成：出口、控制器或授权失效'
    except ValueError:
        return '拦截：响应或请求不符合限制'
    except Exception:
        return '未完成：访问或隔离处理失败'
    finally:
        net.EXPIRES.reset(until)

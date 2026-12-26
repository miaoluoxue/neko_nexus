import json
import re
import sys
from io import BytesIO


def validate_json(value, depth=0):
    if depth > 16:
        raise ValueError('嵌套过深')
    if isinstance(value, (dict, list)):
        if len(value) > 1024:
            raise ValueError('字段过多')
        for item in value.values() if isinstance(value, dict) else value:
            validate_json(item, depth+1)


def unique(items):
    if len(dict(items)) != len(items):
        raise ValueError('重复字段')
    return dict(items)


def decode(mode, raw, field=(), shape='any'):
    if mode in ('image', 'preview'):
        from PIL import Image, ImageOps
        with Image.open(BytesIO(raw), formats=['JPEG', 'PNG', 'WEBP']) as image:
            if image.width * image.height > 16000000 or getattr(image, 'is_animated', False):
                raise ValueError('图片尺寸或帧数不支持')
            view = ImageOps.exif_transpose(image)
            if shape == 'square' and view.width != view.height:
                raise ValueError('不是方图')
            if shape == 'portrait' and view.width >= view.height:
                raise ValueError('不是竖图')
            if shape == 'landscape' and view.width <= view.height:
                raise ValueError('不是横图')
            view.thumbnail((400, 300) if mode == 'preview' else (2048, 2048))
            out = BytesIO()
            clean = view.convert('RGB')
            clean.info.clear()
            clean.save(out, 'JPEG', quality=84)
            return out.getvalue()
    if field or mode == 'json':
        result = json.loads(raw, object_pairs_hook=unique)
        validate_json(result)
        json.dumps(result, allow_nan=False)
        for key in field:
            result = result[int(key)] if isinstance(result, list) else result[key]
        if result is None:
            raise ValueError('字段为空')
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
    else:
        text = raw.decode('utf-8-sig')
    if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]', text):
        raise ValueError('异常控制字符')
    text = text.strip()
    if not text or text.startswith('<'):
        raise ValueError('无效响应')
    if mode == 'address':
        if len(text) > 2048 or any(c.isspace() for c in text):
            raise ValueError('地址无效')
        return text.encode()
    if re.search(r'://|www\.|data:|file:|javascript:|[\w-]+\.[a-z]{2,}\b', text, re.I):
        raise ValueError('不交付外部链接')
    return text[:2400].encode()


if __name__ == '__main__':
    header = json.loads(sys.stdin.buffer.readline(4096))
    sys.stdout.buffer.write(decode(header['mode'], sys.stdin.buffer.read(), header['field'], header['shape']))

import json
import re
import sys
from datetime import date, datetime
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


LOCATION = ('city', 'date', 'time', '城市', '日期', '时间')
OBSERVATIONS = ('weather', 'condition', 'temperature_c', 'temp_c', 'low_c', 'high_c',
                'rain_probability_pct', '天气', '气温', '最低温', '最高温', '降水概率')
METRICS = ('temperature_2m_min', 'temperature_2m_max', 'temperature_2m',
           'precipitation_probability_max', 'precipitation_probability')


def forecast(data, prefix):
    series = data.get(prefix)
    units = data.get(prefix + '_units')
    if not isinstance(series, dict) or not isinstance(units, dict):
        return None
    times = series.get('time')
    if not isinstance(times, list) or not times:
        return None
    hourly = prefix == 'hourly'
    pattern = r'\d{4}-\d{2}-\d{2}' + (r'[T ]\d{2}:\d{2}(?::\d{2})?' if hourly else '')
    parse = datetime.fromisoformat if hourly else date.fromisoformat
    for stamp in times:
        if not isinstance(stamp, str) or not re.fullmatch(pattern, stamp):
            return None
        try:
            parse(stamp)
        except ValueError:
            return None
    columns = {'time': times}
    selected = {}
    for key in METRICS:
        values = series.get(key)
        valid_units = ('%',) if key.startswith('precipitation') else ('°C', '°F')
        if units.get(key) not in valid_units or not isinstance(values, list) or len(values) != len(times):
            continue
        if any(v is not None and type(v) not in (int, float) for v in values):
            continue
        columns[key] = values
        selected[key] = units[key]
    if not selected:
        return None
    return columns, selected


def weather_json(obj):
    if not isinstance(obj, dict) or obj.get('error'):
        return '{}'
    data = obj.get('data', obj)
    if not isinstance(data, dict) or data.get('error'):
        return '{}'
    facts = {}
    for key in LOCATION + OBSERVATIONS:
        value = data.get(key)
        if type(value) in (str, int, float) and str(value).strip() and len(str(value)) <= 64:
            if isinstance(value, str):
                check_text(value)
            facts[key] = value
    daily = forecast(data, 'daily')
    hourly = forecast(data, 'hourly')
    # 同一组索引覆盖前两天，超限时按整行抽样。
    for limit in (48, 36, 24, 16, 12, 8, 4, 2, 0):
        result = facts.copy()
        for prefix, block, count in (('daily', daily, min(3, limit)), ('hourly', hourly, limit)):
            if not block or not count:
                continue
            columns, units = block
            size = min(len(columns['time']), 48 if prefix == 'hourly' else 3)
            indices = range(size) if size <= count else [i * (size - 1) // (count - 1) for i in range(count)]
            rows = {key: [values[i] for i in indices] for key, values in columns.items()}
            kept = {key: unit for key, unit in units.items() if any(v is not None for v in rows[key])}
            if kept:
                result[prefix] = {key: rows[key] for key in ('time', *kept)}
                result[prefix + '_units'] = kept
        if not set(result).difference(LOCATION):
            return '{}'
        text = json.dumps(result, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        if len(text) <= 1800:
            return text
    return '{}'


def check_mp4(raw):
    # 只检查容器和视频轨，解码交给用户点击播放后的浏览器。
    if not 24 <= len(raw) <= 3 * 1024 * 1024 or raw[4:8] != b'ftyp':
        raise ValueError('视频格式或长度无效')
    count = 0

    def boxes(start, end):
        nonlocal count
        while start < end:
            count += 1
            size = int.from_bytes(raw[start:start+4], 'big')
            if count > 4096 or size < 8 or start + size > end:
                raise ValueError('视频容器结构异常')
            yield raw[start+4:start+8], start+8, start+size
            start += size

    root = list(boxes(0, len(raw)))
    if not any(k == b'mdat' and end > pos for k, pos, end in root):
        raise ValueError('缺少视频数据')
    level = root
    for kind in (b'moov', b'trak', b'mdia'):
        level = [child for k, pos, end in level if k == kind for child in boxes(pos, end)]
    if not any(k == b'hdlr' and end-pos >= 12 and raw[pos+8:pos+12] == b'vide' for k, pos, end in level):
        raise ValueError('缺少视频轨')


def card_rows(items, paths, limit):
    if not isinstance(items, list) or not items:
        raise ValueError('列表为空或路径无效')
    rows = []
    for item in items[:limit]:
        cells = []
        for path in paths:
            value = item
            for key in path.split('.'):
                value = value.get(key) if isinstance(value, dict) else None
            if type(value) not in (str, int, float, bool) or not str(value).strip():
                cells.append('')
                continue
            text = ' '.join(check_text(str(value)).split())
            cells.append(text[:62] + '…' if len(text) > 63 else text)
        if any(cells):
            rows.append(cells)
    if not rows:
        raise ValueError('列表没有可展示字段')
    return json.dumps(rows, ensure_ascii=False).encode()


def decode(mode, raw, field=(), shape='any'):
    if mode == 'video':
        check_mp4(raw)
        return b'mp4'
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
            if 'A' in view.getbands() or 'transparency' in view.info:
                rgba = view.convert('RGBA')
                clean = Image.new('RGB', view.size, 'white')
                clean.paste(rgba, mask=rgba.getchannel('A'))
            else:
                clean = view.convert('RGB')
            clean.info.clear()
            clean.save(out, 'JPEG', quality=84)
            return out.getvalue()
    if field and mode == 'weather_text':
        raise ValueError('天气路径须使用结构化模式')
    if field or mode in ('json', 'weather', 'card'):
        result = json.loads(raw, object_pairs_hook=unique)
        validate_json(result)
        json.dumps(result, allow_nan=False)
        for key in field:
            result = result[int(key)] if isinstance(result, list) else result[key]
        if mode == 'card':
            return card_rows(result, *shape)
        if result is None:
            raise ValueError('字段为空')
        if mode == 'weather':
            return check_text(weather_json(result)).encode()
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
    else:
        text = raw.decode('utf-8-sig')
    text = check_text(text, mode == 'address')
    if mode == 'weather_text':
        if any(mark in text for mark in '{}[]') or text.startswith(('"', '```')):
            raise ValueError('天气文本疑似结构化数据')
        text = text[:500]
        if not any(unit in text for unit in ('雨', '晴', '雪', '℃', '°C', '度', '阴', '云')):
            raise ValueError('天气资料不足')
    return text[:2400].encode()


def check_text(text, address=False):
    if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]', text):
        raise ValueError('异常控制字符')
    text = text.strip()
    if not text or text.startswith('<'):
        raise ValueError('无效响应')
    if address:
        if len(text) > 2048 or any(c.isspace() for c in text):
            raise ValueError('地址无效')
        return text
    if re.search(r'://|www\.|data:|file:|javascript:|[\w-]+\.[a-z]{2,}\b', text, re.I):
        raise ValueError('不交付外部链接')
    return text


if __name__ == '__main__':
    header = json.loads(sys.stdin.buffer.readline(4096))
    sys.stdout.buffer.write(decode(header['mode'], sys.stdin.buffer.read(), header['field'], header['shape']))

"""Render only the bounded projection returned by the decoder."""
import json
from io import BytesIO

from ..sandbox.decoder import check_text


def fonts():
    from PIL import ImageFont
    for path in ('C:/Windows/Fonts/msyh.ttc', '/System/Library/Fonts/PingFang.ttc',
                 '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
                 '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc'):
        try:
            return [ImageFont.truetype(path, size) for size in (38, 29, 24, 20)]
        except OSError:
            continue
    raise FileNotFoundError('需要系统中文字体')


def lines(text, font, width, count):
    for line in range(count):
        if font.getlength(text) <= width:
            yield text
            return
        last = line == count - 1
        left, right = 0, len(text)
        while left + 1 < right:
            mid = (left + right) // 2
            if font.getlength(text[:mid] + ('…' if last else '')) <= width:
                left = mid
            else:
                right = mid
        yield text[:left].rstrip() + ('…' if last else '')
        text = text[left:].lstrip()


def render_card(row, payload):
    from PIL import Image, ImageDraw
    columns = row['columns']
    rows = json.loads(payload)
    if not isinstance(rows, list) or not 1 <= len(rows) <= row['limit']:
        raise ValueError('列表无效')
    heading, title, body, small = fonts()
    ink, accent = '#282d32', '#b74930'
    canvas = Image.new('RGB', (1000, 2048), '#faf7ef')
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, 1000, 8), accent)
    draw.text((40, 31), next(lines(check_text(row['name']), heading, 714, 1)), ink, heading)
    draw.text((958, 57), f'猫枢   /   {len(rows):02} 条', accent, small, anchor='rm')
    y = 106
    for i, cells in enumerate(rows, 1):
        if not isinstance(cells, list) or len(cells) != len(columns) or not any(cells):
            raise ValueError('列数无效')
        draw.line((40, y, 960, y), '#dad5c9', 2)
        y += 14
        draw.text((40, y), f'{i:02}', accent, title)
        first = True
        for col, value in zip(columns, cells):
            if not isinstance(value, str) or len(value) > 63:
                raise ValueError('字段无效')
            if not value:
                continue
            label = col['label']
            text = (check_text(label) + ' · ' if label else '') + check_text(value)
            font = title if first else body
            for line in lines(text, font, 856, 2 if len(columns) <= 2 or (first and len(columns) == 3) else 1):
                draw.text((100, y), line, ink if first else '#535a60', font, stroke_width=int(first))
                y += 40 if first else 34
            first = False
        y += 14
    out = BytesIO()
    canvas.crop((0, 0, 1000, y + 14)).save(out, 'JPEG', quality=89)
    return out.getvalue()

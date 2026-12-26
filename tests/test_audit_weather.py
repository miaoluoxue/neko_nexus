import json
import subprocess
import sys
import unittest
from io import BytesIO

from PIL import Image
from test_wallpaper import app, decoder

coach = app.core.companion
ROW = dict(name='天气', description='城市气象', capability='forecast', kind='json')


class WeatherAudit(unittest.TestCase):
    def test_standalone_long_payload(self):
        obj = {'note': '雨机密' * 3000, 'city': '上海', 'rain_probability_pct': 0}
        header = dict(mode='weather', field=['items', '0'], shape='any')
        payload = json.dumps(header) + '\n' + json.dumps({'items': [obj]}, ensure_ascii=False)
        output = subprocess.check_output([sys.executable, '-I', '-B', decoder.__file__], input=payload.encode())
        self.assertEqual(json.loads(output), {'city': '上海', 'rain_probability_pct': 0})
        self.assertEqual(coach.weather_facts(output.decode()), output.decode())

    def test_forecast_alignment(self):
        days = [f'2026-12-{day}' for day in range(20, 27)]
        times = [f'{day}T{hour:02}:00' for day in days for hour in range(24)]
        temp = [i / 10 for i in range(len(times))]
        rain = [i % 101 for i in range(len(times))]
        data = dict(hourly=dict(time=times, temperature_2m=temp, precipitation_probability=rain,
                                temperature_2m_max=[1], temperature_2m_min=rain, extra=rain),
                    hourly_units=dict(temperature_2m='°C', precipitation_probability='%',
                                      temperature_2m_max='°C', temperature_2m_min='%', extra='%'),
                    daily=dict(time=days, temperature_2m_min=list(range(7))),
                    daily_units=dict(temperature_2m_min='°F'))
        text = decoder.decode('weather', json.dumps({'data': data}).encode()).decode()
        self.assertLessEqual(len(text), 1800)
        result = json.loads(text)
        self.assertEqual(json.loads(coach.weather_facts(text)), result)
        self.assertEqual(result['daily']['time'], days[:3])
        self.assertEqual(result['daily_units'], {'temperature_2m_min': '°F'})
        self.assertEqual(result['hourly_units'], {'temperature_2m': '°C', 'precipitation_probability': '%'})
        rows = result['hourly']
        self.assertEqual(set(rows), {'time', 'temperature_2m', 'precipitation_probability'})
        positions = [times.index(t) for t in rows['time']]
        self.assertLessEqual(len(positions), 48)
        self.assertTrue(any(18 <= i < 24 for i in positions))
        self.assertTrue(any(30 <= i < 36 for i in positions))
        self.assertEqual(rows['temperature_2m'], [temp[i] for i in positions])
        self.assertEqual(rows['precipitation_probability'], [rain[i] for i in positions])

    def test_budget_samples_whole_rows(self):
        times = [f'2026-12-{20 + i // 24}T{i % 24:02}:00:00' for i in range(48)]
        values = [i + 0.123456789 for i in range(48)]
        data = dict(hourly=dict(time=times, temperature_2m=values, precipitation_probability=values),
                    hourly_units=dict(temperature_2m='°C', precipitation_probability='%'))
        text = decoder.decode('weather', json.dumps(data).encode()).decode()
        self.assertLessEqual(len(text), 1800)
        self.assertEqual(coach.weather_facts(text), text)
        rows = json.loads(text)['hourly']
        self.assertLess(len(rows['time']), 48)
        self.assertEqual(rows['time'][-1], times[-1])
        expected = [values[times.index(t)] for t in rows['time']]
        self.assertEqual(rows['temperature_2m'], expected)
        self.assertEqual(rows['precipitation_probability'], expected)

    def test_invalid_json_never_plain(self):
        for raw in ('{"weather":"雨",', '{"weather":"雪","weather":"雨"}', '{"temp_c":NaN}',
                    '{"weather":"晴 https://example.org"}', '{"weather":"晴\\u202e"}',
                    '[' * 18 + '0' + ']' * 18, json.dumps([1] * 1025)):
            with self.assertRaises(ValueError):
                decoder.decode('weather', raw.encode())
            self.assertFalse(coach.weather_facts(raw))
        for raw in ('{"city":"雨城"}', '{"data":{"error":true,"weather":"晴"}}', '20'):
            self.assertEqual(decoder.decode('weather', raw.encode()), b'{}')
            self.assertFalse(coach.weather_facts(raw))

    def test_text_only_when_explicit(self):
        text = decoder.decode('weather_text', ('今晚有雨' * 200).encode()).decode()
        self.assertEqual(len(text), 500)
        row = dict(ROW, kind='text')
        self.assertIn('今晚有雨', coach.response(row, text, 'rain'))
        self.assertNotIn('今晚有雨', coach.response(dict(row, field='data'), text, 'rain'))
        for raw in ('{"note":"雨', '["雨"', '晴' * 600 + 'https://example.org', '<html>晴', '雪\x00'):
            with self.assertRaises(ValueError):
                decoder.decode('weather_text', raw.encode())
            self.assertNotIn(raw, coach.response(row, raw, 'rain'))

    def test_transparency(self):
        for mode in ('preview', 'image'):
            for fmt, color, expected in [('RGBA', (0, 0, 0, 0), 255), ('LA', (0, 128), 127), ('P', 0, 255)]:
                image = Image.new(fmt, (32, 32), color)
                if fmt == 'P':
                    image.info['transparency'] = 0
                buf = BytesIO()
                image.save(buf, 'PNG')
                with Image.open(BytesIO(decoder.decode(mode, buf.getvalue()))) as out:
                    self.assertEqual(out.format, 'JPEG')
                    for value in out.getpixel((16, 16)):
                        self.assertAlmostEqual(value, expected, delta=3)

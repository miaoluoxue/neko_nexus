import json
import importlib.util
import sys
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sdk = SimpleNamespace(NekoPluginBase=object, Ok=lambda value: value, neko_plugin=lambda cls: cls,
                      plugin_entry=lambda **_: lambda fn: fn)
spec = importlib.util.spec_from_file_location('test_nexus', ROOT / '__init__.py')
app = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'plugin.sdk.plugin': sdk, 'test_nexus': app}):
    spec.loader.exec_module(app)
w = app.wallpaper


def sample():
    buf = BytesIO()
    Image.new('RGB', (40, 80)).save(buf, 'PNG')
    return buf.getvalue()


class Sources(unittest.TestCase):
    def test_off(self):
        for data in ('{', '{"enabled":false}', '{"enabled":true,"sources":[]}'):
            config = Mock()
            config.read_text.return_value = data
            get = Mock()
            self.assertEqual(w.resolve('anime', 'any', get, config), ('unavailable', None))
            get.assert_not_called()

    def test_fallback(self):
        get = Mock(side_effect=[('', b'bad'), ('', sample())])
        key, data = w.resolve('anime', 'any', get, ROOT / 'settings.example.json')
        self.assertEqual(key, 'alcy_mp')
        self.assertEqual(Image.open(BytesIO(data)).format, 'JPEG')

    def test_shape(self):
        with self.assertRaises(ValueError):
            w.normalize(sample(), 'landscape')

    def test_redirect(self):
        get = Mock(return_value=('https://invalid.example/a', b''))
        with self.assertRaises(ValueError):
            w.fetch(w.SOURCES[0], get)
        self.assertEqual(get.call_count, 1)

    def test_budget(self):
        with self.assertRaises(ValueError):
            w.fetch(w.SOURCES[0], lambda url: ('', b'x' * (w.LIMIT + 1)))

    def test_json(self):
        source = w.Source('test', 'anime', 'portrait', w.SOURCES[1].url, ('data', 'url'))
        get = Mock(side_effect=[('', b'{"data":{"url":"/img"}}'), ('', sample())])
        self.assertEqual(w.fetch(source, get), sample())
        get.assert_called_with('https://t.alcy.cc/img')


class Delivery(unittest.IsolatedAsyncioTestCase):
    async def test_receipts(self):
        plugin = app.NekoNexusPlugin()
        plugin.ctx = SimpleNamespace(_current_lanlan='小白')
        for receipt, expected in [({'submitted': True}, 'submitted'), (None, 'unknown'),
                                  ({'submitted': False}, 'rejected')]:
            plugin.push_message = Mock(return_value=receipt)
            with patch.object(app, 'resolve', return_value=('alcy_mp', sample())), \
                 patch.object(app, 'allowed', return_value={'alcy_mp'}):
                result = await plugin.share_wallpaper()
            self.assertEqual(result['status'], expected)
            plugin.push_message.assert_called_once()
            kwargs = plugin.push_message.call_args.kwargs
            self.assertEqual(kwargs['ai_behavior'], 'blind')
            self.assertEqual(kwargs['target_lanlan'], '小白')

    async def test_disabled_during_download(self):
        plugin = app.NekoNexusPlugin()
        plugin.push_message = Mock()
        with patch.object(app, 'resolve', return_value=('alcy_mp', sample())), \
             patch.object(app, 'allowed', return_value=set()):
            await plugin.share_wallpaper()
        plugin.push_message.assert_not_called()

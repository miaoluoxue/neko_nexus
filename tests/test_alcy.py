import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock

from test_wallpaper import app, decoder, sample, isolated_decode

reg = app.core.registry
sec = app.core.security
service = app.capabilities.wallpaper.service


class Alcy(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for stub in (patch.multiple(reg, SETTINGS=root/'config.json', LEGACY=root/'old.json'),
                     patch.object(sec, 'DB', root/'audit.db'),
                     patch.object(app.sandbox.channel, 'process', isolated_decode)):
            stub.start()
            self.addCleanup(stub.stop)

    def test_inventory(self):
        sources = [s for s in reg.SOURCES if s.provider == 'alcy']
        expected = 'pc mp moe moemp ys ysmp fj miku mikump bd tx lai xhl ycy moez ysz mikuz'.split()
        self.assertEqual({s.url for s in sources}, {'https://t.alcy.cc/'+p for p in expected})
        self.assertEqual(reg.allowed(), reg.DEFAULT)
        self.assertFalse(app.core.discovery.lookup('初音'))

    def test_chat(self):
        keys = ['alcy_mikump','alcy_mikuz']
        reg.SETTINGS.write_text(json.dumps(dict(enabled=True, sources=keys)))
        for source in reg.SOURCES:
            if source.key in keys:
                sec.decide(source.key, sec.fingerprint(source), 'chat')
        guide = app.core.discovery.lookup('来张初音手机壁纸')['builtin.wallpaper']
        self.assertIn(('miku','portrait'), guide['options'])
        get = Mock(return_value=('', sample()))
        self.assertEqual(service.resolve('miku','portrait',get)[0], 'alcy_mikump')
        self.assertEqual(service.resolve('miku','any',get)[0], 'alcy_mikuz')
        self.assertEqual(service.resolve('miku','landscape',get)[0], 'unavailable')
        self.assertEqual(get.call_count, 2)

    def test_avatar(self):
        with self.assertRaises(ValueError):
            decoder.decode('image', sample(), shape='square')

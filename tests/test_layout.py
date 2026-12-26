import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core import registry


class Layout(unittest.TestCase):
    def test_root(self):
        self.assertEqual({p.name for p in ROOT.glob('*.py')}, {'__init__.py'})
        self.assertFalse((ROOT / 'packs').exists())
        self.assertFalse([p for p in ROOT.glob('*.json') if p.name != 'settings.json'])

    def test_data(self):
        for path in (ROOT / 'data').rglob('*.json'):
            self.assertGreaterEqual(len(path.relative_to(ROOT / 'data').parts), 3, path)
        self.assertTrue((ROOT / 'data/config/nexus/settings.example.json').is_file())
        self.assertTrue((ROOT / 'data/packs/wallpaper/alcy.json').is_file())

    def test_config_precedence(self):
        with TemporaryDirectory() as tmp:
            old = Path(tmp) / 'settings.json'
            new = Path(tmp) / 'data/config/nexus/settings.json'
            new.parent.mkdir(parents=True)
            with patch.multiple(registry, SETTINGS=new, LEGACY=old):
                self.assertEqual(registry.allowed(), registry.DEFAULT)
                old.write_text('{"enabled":true,"sources":["alcy_mp"]}', encoding='utf8')
                self.assertEqual(registry.allowed(), {'alcy_mp'})
                new.write_text('{', encoding='utf8')
                self.assertFalse(registry.allowed())
                new.write_text('{"enabled":true,"sources":["alcy_pc"]}', encoding='utf8')
                self.assertEqual(registry.allowed(), {'alcy_pc'})

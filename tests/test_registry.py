import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import registry


class RegistryTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.row = dict(id='test_pc', path='/random', theme='anime', shape='landscape')

    def load(self, *rows):
        pack = dict(provider='test', hosts=['images.example.org'], sources=rows)
        (self.root / 'test.json').write_text(json.dumps(pack), encoding='utf8')
        return registry.load(self.root)

    def test_query(self):
        sources, errors = self.load(dict(self.row, query={'type': 'a&b', 'n': 1}, field=['url']))
        self.assertFalse(errors)
        self.assertEqual(sources[0].url, 'https://images.example.org/random?type=a%26b&n=1')
        self.assertEqual(sources[0].field, ('url',))
        self.assertFalse(registry.allowed(self.root / 'missing', sources))

    def test_duplicate(self):
        sources, errors = self.load(self.row, self.row)
        self.assertFalse(sources)
        self.assertTrue(errors)

    def test_isolation(self):
        (self.root / 'bad.json').write_text('{', encoding='utf8')
        sources, errors = self.load(self.row, dict(self.row, path='//wrong.example.org'))
        self.assertEqual(len(errors), 2)
        self.assertEqual(len(sources), 1)

    def test_switch(self):
        path = self.root / 'options'
        for disabled in ([], ['alcy'], []):
            data = dict(enabled=True, sources=['alcy_pc'], disabled_providers=disabled)
            path.write_text(json.dumps(data), encoding='utf8')
            self.assertEqual(registry.allowed(path), set() if disabled else {'alcy_pc'})

    def test_legacy(self):
        self.assertEqual(registry.allowed(registry.SETTINGS.with_name('settings.example.json')), registry.DEFAULT)

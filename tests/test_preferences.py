import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from test_wallpaper import app


class Preferences(unittest.IsolatedAsyncioTestCase):
    async def test_restart(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'settings.json'
            with patch.multiple(app.core.registry, SETTINGS=path, LEGACY=Path(tmp)/'old.json'), patch.object(app.core.security,'DB',Path(tmp)/'private.db'):
                first = app.NekoNexusPlugin()
                before = (await first.manage_sources()).value
                prefs = dict(theme='dark',skin='postal',tab=3,category='images',kind='image',scope='隔离中')
                result = (await first.manage_sources(change={'action':'preferences','value':prefs})).value
                self.assertTrue(result['saved'])
                saved = (await first.manage_sources(revision=before['revision'], change={'action':'global','value':False})).value
                self.assertFalse(saved['enabled'])
                self.assertEqual(saved['preferences'],prefs)
                script = '''import sys,json
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from core import registry,preferences
registry.SETTINGS=Path(sys.argv[2])
print(json.dumps([registry.settings()['enabled'],preferences.load()]))'''
                raw = subprocess.check_output([sys.executable,'-I','-B','-c',script,str(app.core.registry.ROOT),str(path)])
                self.assertEqual(json.loads(raw),[False,prefs])
                with self.assertRaises(ValueError):
                    app.core.preferences.save(dict(prefs,search='不应保存'))
                self.assertEqual(app.core.preferences.load(),prefs)
                path.with_name('ui.json').write_text('{',encoding='utf8')
                self.assertEqual(app.core.preferences.load(),{})
                self.assertFalse(app.core.registry.settings()['enabled'])

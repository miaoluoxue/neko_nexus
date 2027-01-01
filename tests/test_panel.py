import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_wallpaper import isolated_decode, app, sample

reg = app.core.registry
manage = app.core.management


class Panel(unittest.TestCase):
    def setUp(self):
        worker = patch.object(app.sandbox.channel, 'process', isolated_decode)
        worker.start()
        self.addCleanup(worker.stop)
        audit = TemporaryDirectory()
        self.addCleanup(audit.cleanup)
        gate = patch.object(app.core.security, 'DB', Path(audit.name) / 'test.db')
        gate.start()
        self.addCleanup(gate.stop)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        override = patch.multiple(reg, SETTINGS=path / 'settings.json', LEGACY=path / 'old.json')
        override.start()
        self.addCleanup(override.stop)

    def change(self, action, key='', **kwargs):
        return manage.update(manage.snapshot()['revision'], dict(action=action, id=key, **kwargs))

    def test_edit_apply_delete(self):
        key = 'alcy_user'
        row = dict(provider='alcy', id=key, theme='anime', shape='portrait', path='/one')
        self.change('add', key, row=row)
        self.assertNotIn(key, reg.allowed())
        self.change('source', key, value=True)
        self.change('edit', key, row=dict(row, path='/two'))
        self.assertNotIn(key, reg.allowed())
        self.change('source', key, value=True)
        self.change('chat', key, value=True)
        app.core.security.decide(key, next(r['digest'] for r in manage.snapshot()['rows'] if r['id'] == key), 'chat')
        def get(url):
            self.assertEqual(url, 'https://t.alcy.cc/two')
            return '', sample()
        self.assertEqual(app.capabilities.wallpaper.service.resolve('anime', 'portrait', get)[0], key)
        self.change('delete', key)
        self.assertNotIn(key, reg.allowed())

    def test_switch(self):
        self.change('source', 'alcy_pc', value=False)
        self.change('provider', 'alcy', value=False)
        self.assertFalse(reg.allowed())
        self.change('provider', 'alcy', value=True)
        self.assertEqual(reg.allowed(), {'alcy_mp', 'alcy_moe'})
        self.change('global', value=False)
        with patch.object(app.entries.panel, 'fetch') as get:
            with self.assertRaises(ValueError):
                app.entries.panel.preview('alcy_mp')
            get.assert_not_called()

    def test_stale(self):
        token = manage.snapshot()['revision']
        self.change('global', value=False)
        with self.assertRaises(ValueError):
            manage.update(token, dict(action='global', value=True))
        self.assertFalse(reg.allowed())

    def test_invalid(self):
        with self.assertRaises(ValueError):
            self.change('delete', 'alcy_pc')
        with self.assertRaises(ValueError):
            self.change('add', 'x', row=dict(id='x', provider='unknown'))
        self.assertFalse(reg.SETTINGS.exists())

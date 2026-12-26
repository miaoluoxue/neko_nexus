import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_wallpaper import app

reg = app.core.registry
manager = app.core.management


class Categories(unittest.TestCase):
    def setUp(self):
        audit = TemporaryDirectory()
        self.addCleanup(audit.cleanup)
        gate = patch.object(app.core.security, 'DB', Path(audit.name) / 'test.db')
        gate.start()
        self.addCleanup(gate.stop)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        paths = patch.multiple(reg, SETTINGS=root / 'settings.json', LEGACY=root / 'old.json')
        paths.start()
        self.addCleanup(paths.stop)

    def save(self, action, key='', **kwargs):
        return manager.update(manager.snapshot()['revision'], dict(action=action, id=key, **kwargs))

    def create(self, path='/query'):
        row = dict(id='demo_one', provider='demo', name='示例', capability='lookup', description='查询',
                   method='GET', path=path, kind='text', field='', query={}, priority=50, input='')
        return self.save('service_add', row['id'], row=row, newCategory='自用', newHost='api.example.org', remember=True)

    def test_create_and_disable(self):
        result = self.create()
        group = result['defaultCategory']
        self.assertEqual(result['categories'][group], '自用')
        self.assertEqual(result['defaultPlatform'], 'demo')
        self.assertFalse(app.core.integrations.active(reg.settings()))
        self.save('source', 'demo_one', value=True)
        self.save('chat', 'demo_one', value=True)
        for on in (True, False, True):
            self.save('category_switch', group, value=on)
            for chat in (False, True):
                self.assertEqual(bool(app.core.integrations.active(reg.settings(), chat)), on)

    def test_duplicate(self):
        self.save('category_add', value='宠物')
        with self.assertRaises(ValueError):
            self.save('category_add', value=' 宠物 ')

    def test_rollback(self):
        before = manager.snapshot()
        with self.assertRaises(ValueError):
            self.create('invalid')
        self.assertEqual(before, manager.snapshot())

    def test_move_builtin(self):
        group = self.create()['defaultCategory']
        self.save('classify', 'alcy_pc', value=group)
        self.save('category_rename', group, value='宠物')
        self.save('category_switch', group, value=False)
        self.assertNotIn('alcy_pc', reg.allowed())
        self.assertIn('alcy_mp', reg.allowed())
        state = self.save('category_delete', group)
        self.assertEqual(state['defaultCategory'], 'other')
        self.assertEqual({r['id'] for r in state['rows'] if r['category'] == 'other'}, {'demo_one', 'alcy_pc'})

    def test_default_platform_removal(self):
        self.save('platform_add', 'custom', host='api.example.org')
        self.save('default_platform', 'custom')
        self.assertEqual(self.save('platform_delete', 'custom')['defaultPlatform'], '')

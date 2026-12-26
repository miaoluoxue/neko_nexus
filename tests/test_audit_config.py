import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_wallpaper import app

reg = app.core.registry
api = app.core.integrations
manage = app.core.management


class AuditConfig(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for mock in (patch.multiple(reg, SETTINGS=root / 'settings.json', LEGACY=root / 'old.json'),
                     patch.object(app.core.security, 'DB', root / 'audit.db'),
                     patch.object(app.sandbox.channel, 'session', side_effect=ConnectionError)):
            mock.start()
            self.addCleanup(mock.stop)
        self.service = dict(id='book', name='书籍', provider='lib', capability='search', description='',
                            method='GET', path='/search', kind='text', field='', priority=5,
                            input='keyword', query={'author': 'abc'})
        self.wall = dict(id='alcy_extra', provider='alcy', theme='anime', shape='portrait',
                         path='/extra', query={'keyword': 'abc', 'author': 'xyz'})
        self.data = dict(enabled=True, sources=['book', 'alcy_extra', 'alcy_pc'],
                         platforms={'lib': 'books.example.org'}, services=[self.service], custom=[self.wall])

    def save(self):
        reg.SETTINGS.write_text(json.dumps(self.data), encoding='utf8')

    def change(self, action, key='', **kwargs):
        return manage.update(manage.snapshot()['revision'], dict(action=action, id=key, **kwargs))

    def test_isolation_and_preservation(self):
        self.data['services'][:0] = [None, {'id': []}, dict(self.service, id='bad', query={'token': 'PRIVATE'})]
        self.data['custom'][:0] = [False, dict(self.wall, id='alcy_bad', query={'password': 'PRIVATE'})]
        self.data['platforms'].update(alcy='other.example.org', wrong='PRIVATE.local', invalid=[])
        self.save()
        self.assertEqual(api.active(reg.settings()), [self.service])
        self.assertEqual(reg.allowed(), {'alcy_pc', 'alcy_extra'})
        state = manage.snapshot()
        self.assertEqual(len(state['issues']), 8)
        self.assertTrue(all(isinstance(i, str) for i in state['issues']))
        self.assertNotIn('PRIVATE', json.dumps(state))
        self.assertEqual(state['platforms']['alcy'], 't.alcy.cc')
        self.assertTrue({'book', 'alcy_extra'} <= {r['id'] for r in state['rows']})
        self.change('service_edit', 'book', row=dict(self.service, name='改名'))
        self.change('edit', 'alcy_extra', row=dict(self.wall, path='/new'))
        saved = json.loads(reg.SETTINGS.read_text(encoding='utf8'))
        for section in ('services', 'custom'):
            self.assertEqual(saved[section][:-1], self.data[section][:-1])
        self.assertEqual(saved['platforms'], self.data['platforms'])

    def test_invalid_containers(self):
        self.data.update(platforms=[], services=None, custom='PRIVATE')
        self.save()
        self.assertEqual(reg.allowed(), {'alcy_pc'})
        self.assertFalse(api.active(reg.settings()))
        state = self.change('source', 'alcy_pc', value=False)
        self.assertEqual(len(state['issues']), 3)
        self.assertEqual(json.loads(reg.SETTINGS.read_text())['custom'], 'PRIVATE')

    def test_duplicate_ids(self):
        self.save()
        digest = next(r['digest'] for r in manage.snapshot()['rows'] if r['id'] == 'book')
        app.core.security.decide('book', digest, 'chat')
        self.data['services'] += [dict(self.service, path='/other'), dict(self.service, id='alcy_extra'),
                                  dict(self.service, id='alcy_pc')]
        self.save()
        self.assertFalse(api.active(reg.settings()))
        self.assertEqual(reg.allowed(), {'alcy_pc'})
        state = manage.snapshot()
        self.assertFalse({'book', 'alcy_extra'} & {r['id'] for r in state['rows']})
        self.assertTrue(next(r for r in state['rows'] if r['id'] == 'alcy_pc')['builtin'])
        for action, key in [('service_delete', 'book'), ('edit', 'alcy_extra'), ('service_delete', 'alcy_pc')]:
            with self.assertRaises(ValueError):
                self.change(action, key, row=self.wall)
        self.assertEqual(json.loads(reg.SETTINGS.read_text()), self.data)

    def test_invalid_row_reserves_id(self):
        self.data['custom'].insert(0, {'id': 'alcy_extra'})
        self.data['services'].insert(0, {'id': 'reserved'})
        self.save()
        self.assertNotIn('alcy_extra', reg.allowed())
        with self.assertRaises(ValueError):
            self.change('service_add', 'reserved', row=dict(self.service, id='reserved'))

    def test_domains_and_credentials(self):
        self.save()
        self.assertFalse(manage.snapshot()['issues'])
        for host in ('api.internal', 'api.local'):
            with self.assertRaises(ValueError):
                self.change('platform_add', 'bad', host=host)
            self.assertNotIn('bad', api.platforms({'platforms': {'bad': host}}))
            pack = dict(provider='bad', hosts=[host], sources=[dict(id='bad_a', path='/', theme='anime', shape='portrait')])
            (reg.SETTINGS.parent / 'bad.json').write_text(json.dumps(pack))
            self.assertFalse(reg.load(reg.SETTINGS.parent)[0])
        for action, row in [('service_edit', self.service), ('edit', self.wall)]:
            with self.assertRaises(ValueError):
                self.change(action, row['id'], row=dict(row, query={'api_key': 'PRIVATE'}))

    def test_pack_duplicate_with_invalid_definition(self):
        row = dict(id='bad_a', path='/', theme='anime', shape='portrait')
        pack = dict(provider='bad', hosts=['api.example.org'], sources=[{'id': 'bad_a'}, row])
        (reg.SETTINGS.parent / 'bad.json').write_text(json.dumps(pack))
        sources, issues = reg.load(reg.SETTINGS.parent)
        self.assertFalse(sources)
        self.assertTrue(issues)

    def test_atomic_cleanup(self):
        self.save()
        state = manage.snapshot()
        before = set(reg.SETTINGS.parent.iterdir())
        original = reg.SETTINGS.read_bytes()
        for module, method in [(manage.json, 'dump'), (manage.os, 'replace')]:
            with patch.object(module, method, side_effect=OSError), self.assertRaises(OSError):
                manage.update(state['revision'], dict(action='global', value=False))
            self.assertEqual(reg.SETTINGS.read_bytes(), original)
            self.assertEqual(set(reg.SETTINGS.parent.iterdir()), before)

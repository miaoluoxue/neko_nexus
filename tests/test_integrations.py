import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from test_wallpaper import isolated_decode, app

reg = app.core.registry
manager = app.core.management
services = app.entries.services
network = app.adapters.public_api


class Integration(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        control = patch.object(app.sandbox.channel, 'session', return_value=('offline-test', 8888))
        control.start()
        self.addCleanup(control.stop)
        policy = patch.object(app.core.traffic, 'policy', return_value={'inputs': {'place':['abc'], 'other':['abc']}})
        policy.start()
        self.addCleanup(policy.stop)
        worker = patch.object(app.sandbox.channel, 'process', isolated_decode)
        worker.start()
        self.addCleanup(worker.stop)
        audit = TemporaryDirectory()
        self.addCleanup(audit.cleanup)
        gate = patch.object(app.core.security, 'DB', Path(audit.name) / 'test.db')
        gate.start()
        self.addCleanup(gate.stop)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        paths = patch.multiple(reg, SETTINGS=root / 'settings.json', LEGACY=root / 'old.json')
        paths.start()
        self.addCleanup(paths.stop)
        self.save('platform_add', 'atlas', host='api.example.org')
        self.row = dict(id='place', provider='atlas', name='地点', capability='search', description='查询地点',
                        method='GET', path='/v1', kind='text', field='data.0.title', query={}, priority=70, input='q')
        self.save('service_add', 'place', row=self.row)
        self.save('source', 'place', value=True)

    def save(self, action, key, **kwargs):
        result = manager.update(manager.snapshot()['revision'], dict(action=action, id=key, **kwargs))

        if action == 'service_add':
            digest = next(r['digest'] for r in result['rows'] if r['id'] == key)
            app.core.security.decide(key, digest, 'chat')

    async def test_permissions(self):
        with patch.object(network, 'send', return_value=b'{"data":[{"title":"ok"}]}') as send:
            self.assertFalse(services.discover(''))
            await services.invoke('search','abc', object())
            send.assert_not_called()
            self.assertEqual((await services.invoke('place','abc'))['output'], 'ok')
            self.save('chat', 'place', value=True)
            self.assertIn('search', services.discover('地点'))
            self.assertIn('ok', (await services.invoke('search','abc',object()))['summary'])
            self.assertEqual(send.call_args.args[3], {'q':'abc'})
            self.save('provider', 'atlas', value=False)
            self.assertFalse(services.discover(''))
            self.assertNotIn('abc', str(manager.snapshot()['events']))

    async def test_fallback(self):
        self.save('chat', 'place', value=True)
        self.save('service_add', 'other', row=dict(self.row, id='other', priority=5, path='/v2'))
        self.save('source', 'other', value=True)
        self.save('chat', 'other', value=True)
        with patch.object(network, 'send', side_effect=[ValueError(),b'{"data":[{"title":"ok"}]}']) as send:
            await services.invoke('search','abc',object())
            self.assertEqual([c.args[1] for c in send.call_args_list], ['/v1','/v2'])

    def test_disallow_credentials(self):
        with self.assertRaises(ValueError):
            self.save('service_edit', 'place', row=dict(self.row, query={'token':'secret'}))

    def test_offline(self):
        with patch.object(network.channel, 'session', side_effect=ConnectionError), patch.object(network, 'HTTPSConnection') as conn:
            with self.assertRaises(ConnectionError):
                network.connection('example.org')
            conn.assert_not_called()

    def test_wallpaper_permission(self):
        self.save('chat', 'alcy_pc', value=False)
        self.assertNotIn('alcy_pc',reg.allowed())
        self.assertIn('alcy_pc',{s.key for s in reg.available(chat=False)})

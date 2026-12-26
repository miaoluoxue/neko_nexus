import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch, Mock
from test_wallpaper import app

sec = app.core.security
reg = app.core.registry
mgr = app.core.management
service = app.capabilities.wallpaper.service


class Security(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for override in (patch.object(sec, 'DB', root/'audit.db'),
                         patch.multiple(reg, SETTINGS=root/'settings.json', LEGACY=root/'old.json')):
            override.start()
            self.addCleanup(override.stop)
        self.source = reg.SOURCES[0]
        self.digest = sec.fingerprint(self.source)

    def test_builtin_quarantine(self):
        get = Mock()
        with self.assertRaises(PermissionError):
            service.fetch(self.source, get)
        get.assert_not_called()
        self.assertEqual(sec.report()[1][0][-1], '拦截')

    def test_explicit_scope(self):
        key = self.source.key
        sec.decide(key, self.digest, 'test')
        self.assertFalse(sec.permitted(key, self.digest, 'chat'))
        self.assertTrue(sec.permitted(key, self.digest, 'test'))
        self.assertFalse(sec.permitted(key, 'changed', 'test'))
        state = mgr.snapshot()
        mgr.update(state['revision'], {'action':'revoke','id':key})
        self.assertFalse(sec.permitted(key, self.digest, 'test'))

    def test_redirect_revocation(self):
        key = self.source.key
        sec.decide(key, self.digest, 'chat')
        def first(url):
            sec.decide(key, self.digest, 'revoke')
            return '/next', b''
        get = Mock(side_effect=first)
        with self.assertRaises(PermissionError):
            service.fetch(self.source, get)
        get.assert_called_once()

    def test_failure_closed(self):
        sec.DB.write_bytes(b'invalid database')
        self.assertFalse(sec.permitted(self.source.key,self.digest,'test'))

    async def test_custom_quarantine(self):
        row = dict(id='sample',provider='alcy',name='测试',method='GET',kind='text',input='q',path='/search',
                   field='',query={},description='',capability='lookup',priority=50)
        for change in [dict(action='service_add', row=row),dict(action='source',value=True),dict(action='chat',value=True)]:
            mgr.update(mgr.snapshot()['revision'],dict(change,id='sample'))
        with patch.object(app.adapters.public_api, 'send') as send:
            await app.entries.services.invoke('sample','private text')
            await app.entries.services.invoke('lookup','private text',Mock())
            send.assert_not_called()
        self.assertNotIn('private text',str(sec.report()))
        self.assertFalse(app.entries.services.discover(''))

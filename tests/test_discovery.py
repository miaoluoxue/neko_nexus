import unittest
from unittest.mock import patch, Mock
from tempfile import TemporaryDirectory
from pathlib import Path
from test_wallpaper import app

reg = app.core.registry
manager = app.core.management
sec = app.core.security


class Routing(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for stub in (patch.multiple(reg, SETTINGS=root/'prefs', LEGACY=root/'legacy'), patch.object(sec, 'DB', root/'audit.db')):
            stub.start()
            self.addCleanup(stub.stop)
        self.plugin = app.NekoNexusPlugin()
        self.plugin.push_message = Mock()

    def save(self, action, key, **kw):
        return manager.update(manager.snapshot()['revision'], dict(action=action, id=key, **kw))

    def add(self, key, capability):
        row = dict(name='馆藏检索', id=key, capability=capability, provider='alcy', kind='text', method='GET',
                   path='/test', description='检索书籍', hint='只需书名', aliases=['借书','找本书'], input='q',
                   priority=10, query={}, field='')
        self.save('service_add',key,row=row)
        self.save('source',key,value=True)
        state = self.save('chat',key,value=True)
        return next(r['digest'] for r in state['rows'] if r['id']==key)

    async def test_live(self):
        tool = self.plugin.tool_nexus
        digest = self.add('library','books')
        self.assertEqual((await tool('list'))['total'],0)
        sec.decide('library',digest,'chat')
        result = await tool('find',keyword='我想借书')
        self.assertEqual(result['capabilities']['books']['value_hint'],'只需书名')
        self.assertNotIn('alcy.cc',str(result))
        self.assertIn('只需书名',(await tool('use',capability='books'))['summary'])
        self.save('revoke','library')
        self.assertEqual((await tool('find',keyword='借书'))['total'],0)
        self.assertIn('没有可用来源',(await tool('use',capability='books',value='样例'))['summary'])

    async def test_ambiguous(self):
        for key, code in [('one','books'),('two','books'),('three','magazines')]:
            sec.decide(key,self.add(key,code),'chat')
        with patch.object(app.entries.services,'adapt') as external:
            result = await self.plugin.tool_nexus('find',keyword='借书')
            self.assertEqual(result['total'],2)
            self.assertIn('询问',result['summary'])
            external.assert_not_called()

    async def test_paging(self):
        with patch.object(app.core.discovery,'lookup',return_value={str(i):{} for i in range(35)}):
            result = await self.plugin.tool_nexus('list',page=5)
            self.assertEqual(list(result['capabilities']),['32','33','34'])
            self.assertIsNone(result['next_page'])

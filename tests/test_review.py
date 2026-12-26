import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from test_wallpaper import app

sec = app.core.security
reg = app.core.registry
mgr = app.core.management
review = app.core.review


class Reviews(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for mock in (patch.multiple(reg, SETTINGS=root/'settings.json', LEGACY=root/'old.json'),
                     patch.object(sec,'DB',root/'audit.db'), patch.object(app.core.traffic,'POLICY',root/'policy'),
                     patch.object(app.sandbox.channel,'DB',root/'queue.db')):
            mock.start()
            self.addCleanup(mock.stop)

    async def change(self, action, **params):
        return await app.entries.panel.dispatch(mgr.snapshot()['revision'], dict(action=action,**params))

    async def test_offline(self):
        with patch('socket.getaddrinfo',side_effect=AssertionError), patch('socket.create_connection',side_effect=AssertionError):
            result = await self.change('review',id='alcy_pc')
            self.assertEqual(result['audit'][0][3],'manual')
            self.assertEqual(result['rows'][0]['permit'],'blocked')
            all_rows = await self.change('review_all')
            self.assertEqual(len(all_rows['audit']),len(result['rows'])+1)
            self.assertFalse(sec.report()[0])

    async def test_auto(self):
        row = dict(id='sample',provider='alcy',name='样例',method='POST',kind='text',input='',path='/search',
                   field='',query={'q':'sample_value'},description='',capability='lookup',priority=50)
        for op in ['service_add','service_edit']:
            result = await self.change(op,id='sample',row=row)
            item = next(x for x in result['rows'] if x['id']=='sample')
            self.assertEqual(item['review']['result'],'需留意')
            self.assertEqual(result['audit'][0][3],'auto')
            self.assertNotIn('sample_value', str(result['audit']))
            self.assertEqual(item['permit'],'blocked')

    async def test_no_implicit_grant(self):
        self.assertIn('error',await self.change('request_permit',id='alcy_pc',value='chat'))
        self.assertFalse(sec.report()[0])

    def test_confirmation(self):
        review.prepare('session')
        state = mgr.snapshot()
        state.update(controller=True, policyReady=True)
        row = state['rows'][0]
        for accepted in (False,True):
            review.request(row,'test','session')
            review.handle('session',lambda:state,lambda *_:accepted,lambda:True)
            self.assertEqual(sec.permitted(row['id'],row['digest'],'test'),accepted)
            self.assertFalse(sec.permitted(row['id'],row['digest'],'chat'))

    def test_stale(self):
        review.prepare('session')
        state = mgr.snapshot()
        state.update(controller=True,policyReady=True)
        row = state['rows'][0]
        review.request(row,'chat','session')
        row['digest']='changed'
        confirm=Mock(return_value=True)
        review.handle('session',lambda:state,confirm,lambda:True)
        confirm.assert_not_called()
        self.assertFalse(sec.report()[0])

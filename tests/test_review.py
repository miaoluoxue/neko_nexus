import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from test_wallpaper import app
import importlib.util
import sys

spec = importlib.util.spec_from_file_location('test_nexus.adapters.trial',Path(__file__).resolve().parents[1]/'adapters/trial.py')
trial = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'test_nexus':app, 'test_nexus.adapters':app.adapters, 'test_nexus.sandbox':app.sandbox}):
    spec.loader.exec_module(trial)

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
            self.assertIsInstance(result['audit'][0], list)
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
            self.assertEqual(item['review']['result'],'高风险')
            self.assertTrue(item['quarantine'])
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

    def test_mode_change_cancels_pending_permit(self):
        review.prepare('session')
        state = mgr.snapshot()
        state.update(controller=True, policyReady=True)
        review.request(state['rows'][0], 'chat', 'session')
        state['direct'] = True
        confirm = Mock(return_value=True)
        review.handle('session', lambda: state, confirm, lambda: True)
        confirm.assert_not_called()
        self.assertFalse(sec.report()[0])

    def test_trial_scope(self):
        review.prepare('session')
        state = mgr.snapshot()
        state.update(controller=True, policyReady=True, desktop=True)
        row = state['rows'][0]
        for decision in [False, 'too_long', True]:
            review.request(row,'trial','session')
            observe = Mock(return_value='已完成')
            review.handle('session',lambda:state,lambda *_:decision,lambda:True,observe)
            self.assertEqual(observe.call_count, int(decision is True))
            self.assertFalse(sec.report()[0])

    def test_trial_redirect(self):
        row = mgr.snapshot()['rows'][0]
        with patch.object(trial.net,'send',return_value=('https://other.example.org/img',b'')) as send:
            self.assertIn('越界',trial.observe(row,lambda:True))
            send.assert_called_once()

    def test_trial_card(self):
        row = dict(kind='card', field='', columns=[dict(path='title', label='')], limit=3,
                   host='example.org', path='/news', query={}, review={'problems':[]})
        with patch.object(trial.net,'send',return_value=('',b'[]')) as send, patch.object(trial.channel,'process') as worker:
            self.assertIn('符合规则',trial.observe(row,lambda:True))
            self.assertEqual(send.call_args.kwargs['kind'],'json')
            worker.assert_called_once_with('card', b'[]', [], [['title'],3])

    def test_trial_decode(self):
        row = mgr.snapshot()['rows'][0]
        with patch.object(trial.net,'send',return_value=('',b'raw')), patch.object(trial.channel,'process',return_value=b'processed') as worker:
            self.assertIn('符合规则',trial.observe(row,lambda:True))
            worker.assert_called_once()

    def test_trial_restrict(self):
        row = mgr.snapshot()['rows'][0]
        with patch.object(trial.net,'send') as send:
            for mod in ({'method':'POST'},{'input':'city'}):
                self.assertIn('未执行',trial.observe(dict(row,**mod),lambda:True))
            send.assert_not_called()

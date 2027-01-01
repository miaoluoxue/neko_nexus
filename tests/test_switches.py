import base64
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from test_wallpaper import app, sample
from test_traffic import reply

reg = app.core.registry
sec = app.core.security
mgr = app.core.management
net = app.adapters.public_api
invoke = app.entries.services.invoke
dispatch = app.entries.panel.dispatch


class Switches(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.conn = Mock()
        for stub in (patch.multiple(reg, SETTINGS=root/'config.json', LEGACY=root/'old.json'),
                     patch.object(sec, 'DB', root/'audit.db'),
                     patch.object(net.channel, 'DB', root/'queue.db'),
                     patch.object(net.traffic, 'POLICY', root/'policy'),
                     patch.object(net, 'public_connection', return_value=self.conn)):
            stub.start()
            self.addCleanup(stub.stop)

    def set_flag(self, action, flag, key=''):
        return mgr.update(mgr.snapshot()['revision'], dict(action=action, value=flag, id=key))

    def add_random_image(self):
        self.set_flag('direct', True)
        row = dict(id='random', provider='alcy', name='随机图片', method='GET', kind='image',
                   input='', path='/api/random', field='', query={'size':'small'},
                   description='', capability='random_image', priority=50)
        mgr.update(mgr.snapshot()['revision'], dict(action='service_add', id='random', row=row))
        self.set_flag('source', True, 'random')

    def add_feed(self, kind, field='', **extra):
        self.set_flag('direct', True)
        row = dict(id='feed', provider='alcy', name='随机内容', method='GET', kind=kind,
                   input='', path='/feed', field=field, query={}, description='', capability='next_item', priority=50, **extra)
        state = mgr.update(mgr.snapshot()['revision'], dict(action='service_add', id='feed', row=row))
        return next(r for r in state['rows'] if r['id']=='feed')

    async def test_news_card(self):
        from PIL import Image, ImageFont
        from io import BytesIO
        cards = app.adapters.cards
        try:
            fonts = cards.fonts()
        except FileNotFoundError:
            fonts = [ImageFont.load_default(size=s) for s in (38,29,24,20)]
        cols = [dict(path=p,label='') for p in ('title','details.brief','time')]
        self.add_feed('card','data',columns=cols,limit=10)
        self.set_flag('source',True,'feed')
        self.set_flag('chat',True,'feed')
        news = dict(title='今日新闻',details=dict(brief='今日简讯'*40),time='12:30',url='https://example.org')
        raw = json.dumps(dict(data=[news]*12)).encode()
        self.conn.getresponse.side_effect = [reply(raw,'application/json') for _ in range(2)]
        push = Mock(return_value={'submitted':True}, __self__=None)
        with patch.object(cards,'fonts',return_value=fonts):
            preview = await dispatch('',dict(action='test',id='feed'))
            result = await invoke('next_item',push=push)
        push.assert_called_once()
        parts = push.call_args.kwargs['parts']
        self.assertEqual(len(parts),1)
        self.assertEqual(base64.b64decode(preview['image']),parts[0]['data'])
        with Image.open(BytesIO(parts[0]['data'])) as img:
            self.assertEqual(img.format,'JPEG')
            self.assertTrue(1000 < img.height <= 2048)
        self.assertNotIn('今日新闻',result['summary'])
        self.assertEqual(self.conn.request.call_count,2)

    def test_card_projection(self):
        decode = net.channel.decoder.decode
        raw = b'[{"a":{"b":0},"url":"https://example.org"},{"a":{"b":2}}]'
        self.assertEqual(json.loads(decode('card',raw,(),[['a.b'],1])),[['0']])
        for path in ('url','missing','a'):
            with self.assertRaises(ValueError):
                decode('card',raw,(),[[path],2])
        for limit,path in [(11,'title'),(True,'title'),(1,'token'),(1,'a.*')]:
            with self.assertRaises(ValueError):
                self.add_feed('card',columns=[dict(path=path,label='')],limit=limit)

    async def test_random_plain_text(self):
        self.add_feed('text')
        self.set_flag('source', True, 'feed')
        self.set_flag('chat', True, 'feed')
        self.conn.getresponse.side_effect = [reply(x.encode(), 'text/plain; charset=UTF-8') for x in ('早安','午安')]
        self.assertEqual((await dispatch('', dict(action='test',id='feed')))['output'], '早安')
        self.assertIn('午安', (await invoke('next_item',push=Mock()))['summary'])
        self.assertEqual(self.conn.request.call_count, 2)

    async def test_video_preview(self):
        def box(tag, body):
            return (len(body)+8).to_bytes(4, 'big') + tag + body
        track = box(b'trak', box(b'mdia', box(b'hdlr', bytes(8)+b'vide')))
        body = box(b'ftyp', b'isom'+bytes(4))+box(b'moov', track)+box(b'mdat', b'x')
        item = self.add_feed('video')
        self.assertTrue(item['quarantine'])
        self.assertIn('error', await dispatch('', dict(action='test',id='feed')))
        self.conn.request.assert_not_called()
        mgr.update(mgr.snapshot()['revision'], dict(action='release', id='feed', digest=item['digest'], acknowledged=True))
        self.set_flag('source', True, 'feed')
        with self.assertRaises(ValueError):
            self.set_flag('chat', True, 'feed')
        self.assertNotIn('next_item', app.core.discovery.lookup(''))
        self.conn.getresponse.return_value = reply(body, 'video/mp4')
        result = await dispatch('', dict(action='test',id='feed'))
        self.assertEqual(base64.b64decode(result['video']), body)
        for invalid in [body[:-1], body.replace(b'vide',b'soun'), body+bytes(3*1024*1024), b'<html>']:
            self.conn.getresponse.return_value = reply(invalid,'video/mp4')
            self.assertIn('error',await dispatch('', dict(action='test',id='feed')))

    async def test_video_json_rejects_external_url(self):
        item = self.add_feed('video', 'url')
        mgr.update(mgr.snapshot()['revision'], dict(action='release', id='feed', digest=item['digest'], acknowledged=True))
        self.set_flag('source', True, 'feed')
        self.conn.getresponse.return_value = reply(b'{"url":"https://other.example.org/v.mp4"}')
        self.assertIn('error',await dispatch('', dict(action='test',id='feed')))
        self.conn.request.assert_called_once()

    async def test_random_image_get(self):
        self.add_random_image()
        redirect = Mock(status=302)
        redirect.getheader.return_value = 'one.png'
        self.conn.getresponse.side_effect = [reply(sample(), 'image/png'), redirect, reply(sample(), 'image/png')]
        result = await dispatch('', dict(action='test', id='random'))
        self.assertIn('image', result)
        self.set_flag('chat', True, 'random')
        push = Mock(return_value={'submitted':True})
        await invoke('random_image', push=push)
        push.assert_called_once()
        self.assertEqual([c.args[1] for c in self.conn.request.call_args_list],
                         ['/api/random?size=small', '/api/random?size=small', '/api/one.png'])

    async def test_random_image_restrictions(self):
        self.add_random_image()
        for location in ('https://other.example.org/image', 'http://t.alcy.cc/image'):
            redirect = Mock(status=302)
            redirect.getheader.return_value = location
            self.conn.getresponse.return_value = redirect
            self.assertIn('error', await dispatch('', dict(action='test', id='random')))
        self.conn.getresponse.return_value = reply(b'{}')
        self.assertIn('error', await dispatch('', dict(action='test', id='random')))
        self.assertEqual(self.conn.request.call_count, 3)

    async def test_warning_and_switches(self):
        self.set_flag('direct', True)
        row = dict(id='sample', provider='alcy', name='地点', method='POST', kind='text',
                   input='q', path='/search', field='', query={}, description='', capability='lookup', priority=50)
        added = mgr.update(mgr.snapshot()['revision'], dict(action='service_add', id='sample', row=row))
        item = next(r for r in added['rows'] if r['id']=='sample')
        self.assertEqual(item['review']['result'], '高风险')
        self.assertTrue(item['quarantine'])
        with self.assertRaisesRegex(ValueError, '已隔离'):
            self.set_flag('source', True, 'sample')
        release = dict(action='release', id='sample', digest=item['digest'])
        with self.assertRaisesRegex(ValueError, '确认'):
            mgr.update(added['revision'], release)
        with self.assertRaisesRegex(ValueError, '配置已变化'):
            mgr.update(added['revision'], dict(release, acknowledged=True, digest='old'))
        released = mgr.update(added['revision'], dict(release, acknowledged=True))
        item = next(r for r in released['rows'] if r['id']=='sample')
        self.assertFalse(item['quarantine'])
        self.assertFalse(item['enabled'] or item['chat'])
        self.set_flag('source', True, 'sample')
        await dispatch('', {'action':'review_all'})
        self.conn.request.assert_not_called()
        self.conn.getresponse.return_value = reply(b'OK', 'text/plain')
        self.assertEqual((await dispatch('', dict(action='test', id='sample', value='abc')))['output'], 'OK')
        self.assertNotIn('lookup', app.core.discovery.lookup(''))
        self.set_flag('chat', True, 'sample')
        self.assertIn('lookup', app.core.discovery.lookup(''))
        self.assertIn('OK', (await invoke('lookup', 'abc', Mock()))['summary'])
        self.assertEqual(self.conn.request.call_count, 2)
        for action, key in [('global',''), ('provider','alcy'), ('category_switch', item['category']),
                            ('source','sample'), ('chat','sample'), ('direct','')]:
            self.set_flag(action, False, key)
            self.assertNotIn('lookup', app.core.discovery.lookup(''))
            await invoke('lookup', 'abc', Mock())
            self.set_flag(action, True, key)
        self.assertEqual(self.conn.request.call_count, 2)
        self.assertFalse(sec.report()[0])
        self.assertFalse(net.channel.DIRECT.get())
        edited = mgr.update(mgr.snapshot()['revision'], dict(action='service_edit', id='sample', row=dict(row,path='/new')))
        self.assertTrue(next(r for r in edited['rows'] if r['id']=='sample')['quarantine'])
        self.assertNotIn('lookup', app.core.discovery.lookup(''))

    async def test_manual_isolation(self):
        state = self.set_flag('direct', True)
        key = 'alcy_mp'
        row = next(r for r in state['rows'] if r['id']==key)
        self.assertFalse(row['quarantine'])
        change = dict(action='isolate', id=key, digest=row['digest'])
        isolated = mgr.update(state['revision'], change)
        self.assertNotIn(key, reg.allowed())
        self.assertIn('alcy_pc', reg.allowed())
        self.assertIn('已隔离',(await dispatch('',dict(action='test',id=key)))['error'])
        self.conn.request.assert_not_called()
        self.set_flag('direct', False)
        self.set_flag('direct', True)
        state = await dispatch(mgr.snapshot()['revision'], dict(action='review_all'))
        self.assertTrue(next(r for r in state['rows'] if r['id']==key)['quarantine'])
        state = mgr.update(state['revision'],dict(change, action='release', acknowledged=True))
        row = next(r for r in state['rows'] if r['id']==key)
        self.assertFalse(row['quarantine'] or row['enabled'] or row['chat'])
        self.assertEqual(isolated['audit'][0][3],'isolate')
        self.assertEqual(state['audit'][0][3],'release')

    async def test_wallpaper_and_revocation(self):
        self.set_flag('direct', True)
        self.conn.getresponse.return_value = reply(sample(), 'image/png')
        result = await dispatch('', dict(action='test', id='alcy_mp'))
        self.assertIn('image', result)
        push = Mock(return_value={'submitted':True})
        share = app.capabilities.wallpaper.gallery.share_batch
        self.assertEqual(await share(push,'anime','portrait',None,1), ('submitted',1))
        self.conn.connect.side_effect = lambda: self.set_flag('source', False, 'alcy_mp')
        await share(push,'anime','portrait',None,1)
        push.assert_called_once()
        self.assertEqual(self.conn.request.call_count, 2)

    async def test_isolate_during_upload(self):
        state = self.set_flag('direct', True)
        row = next(r for r in state['rows'] if r['id']=='alcy_mp')

        async def upload(image, timeout):
            mgr.update(state['revision'], dict(action='isolate', id=row['id'], digest=row['digest']))
            return {'type':'image'}

        host = SimpleNamespace(ctx=SimpleNamespace(images=SimpleNamespace(upload=upload)))
        push = Mock(__self__=host)
        gallery = app.capabilities.wallpaper.gallery
        with patch.object(gallery, 'resolve', return_value=('alcy_mp', b'x'*360001)):
            result = await gallery.share_batch(push, 'anime', 'portrait', None, 1)
        self.assertEqual(result, ('rejected', 0))
        push.assert_not_called()

    def test_isolate_clean_get_and_edit(self):
        row = dict(id='book', provider='alcy', name='书目', method='GET', kind='text',
                   input='', path='/books', field='', query={}, description='', capability='book', priority=50)
        def change(action, **kw):
            return mgr.update(mgr.snapshot()['revision'], dict(action=action, id='book', **kw))
        def item(state):
            return next(r for r in state['rows'] if r['id']=='book')
        added = item(change('service_add', row=row))
        self.assertEqual(added['review']['result'], '规则通过')
        sec.decide('book', added['digest'], 'chat')
        change('source', value=True)
        change('chat', value=True)
        self.assertIn('book', app.core.discovery.lookup(''))
        change('isolate', digest=added['digest'])
        self.assertNotIn('book', app.core.discovery.lookup(''))
        self.assertFalse(sec.permitted('book', added['digest'], 'chat'))
        edited = item(change('service_edit', row=dict(row,path='/other')))
        self.assertTrue(edited['quarantine'])
        with self.assertRaises(ValueError):
            change('release', digest=added['digest'], acknowledged=True)
        released = item(change('release', digest=edited['digest'], acknowledged=True))
        self.assertFalse(released['enabled'] or released['chat'] or released['quarantine'])

    async def test_direct_is_explicit(self):
        with self.assertRaises(ValueError):
            self.set_flag('direct', 'yes')
        await dispatch('', dict(action='test', id='alcy_mp'))
        self.conn.request.assert_not_called()
        self.assertFalse(mgr.snapshot()['direct'])

    def test_backup_cannot_inherit_changed_target(self):
        self.set_flag('direct', True)
        row = dict(id='primary', provider='alcy', name='书目', method='GET', kind='text',
                   input='q', path='/search', field='', query={}, description='', capability='book', priority=50)
        for key in ('primary', 'backup'):
            item = dict(row, id=key, path='/'+key)
            with patch.object(app.core.review, 'submit') as submit:
                state = mgr.update(mgr.snapshot()['revision'], dict(action='service_add', id=key, row=item))
                submit.assert_not_called()
            self.assertEqual(state['audit'][0][3], 'auto')
            self.assertFalse(next(r for r in state['rows'] if r['id']==key)['chat'])
            self.set_flag('source', True, key)
            self.set_flag('chat', True, key)
        data = reg.settings()
        data['services'][0]['path'] = '/changed'
        reg.SETTINGS.write_text(json.dumps(data), encoding='utf8')
        self.assertEqual([r['id'] for r in app.core.integrations.active(reg.settings())], ['backup'])
        self.assertTrue(mgr.snapshot()['issues'])
        self.set_flag('source', True, 'primary')
        self.assertEqual([r['id'] for r in app.core.integrations.active(reg.settings())], ['backup'])
        self.set_flag('chat', True, 'primary')
        self.assertEqual(len(app.core.integrations.active(reg.settings())), 2)
        mgr.update(mgr.snapshot()['revision'], dict(action='service_edit', id='primary', row=row))
        self.assertEqual([r['id'] for r in app.core.integrations.active(reg.settings(), False)], ['backup'])

    def test_blocked_source_cannot_be_enabled(self):
        self.set_flag('direct', True)
        row = dict(id='unsafe', provider='alcy', name='测试', method='GET', kind='text',
                   input='', path='/search', field='', query={'q':'a@example.org'}, description='', capability='book', priority=50)
        mgr.update(mgr.snapshot()['revision'], dict(action='service_add', id='unsafe', row=row))
        for action in ('source', 'chat'):
            with self.assertRaisesRegex(ValueError, '阻止项'):
                self.set_flag(action, True, 'unsafe')
        self.assertNotIn('book', app.core.discovery.lookup(''))
        self.conn.request.assert_not_called()


class PublicHTTPS(unittest.TestCase):
    def test_address_check_and_pin(self):
        def answer(ip):
            return (2, 1, 6, '', (ip,443))
        with patch.object(net.socket, 'getaddrinfo') as lookup, patch.object(net.socket,'create_connection') as connect:
            lookup.return_value = [answer('1.1.1.1'),answer('127.0.0.1')]
            with self.assertRaises(ValueError):
                net.public_connection('api.example.org')
            lookup.return_value = [answer('1.1.1.1')]
            conn = net.public_connection('api.example.org')
            self.assertEqual(conn.host, 'api.example.org')
            conn._create_connection(('api.example.org',443),4,None)
            connect.assert_called_once_with(('1.1.1.1',443),4,None)

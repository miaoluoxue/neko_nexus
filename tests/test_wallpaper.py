import importlib.util
import sys
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sdk = SimpleNamespace(llm_tool=lambda **_: lambda fn: fn, NekoPluginBase=object, Ok=lambda value: type('Result', (dict,), {'value':value})(value), neko_plugin=lambda cls: cls,
                      plugin_entry=lambda **_: lambda fn: fn)
spec = importlib.util.spec_from_file_location('test_nexus', ROOT / '__init__.py')
app = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'plugin.sdk.plugin': sdk, 'test_nexus': app}):
    spec.loader.exec_module(app)
    from test_nexus.sandbox import decoder
w = app.capabilities.wallpaper.service
gallery = app.capabilities.wallpaper.gallery


def sample():
    buf = BytesIO()
    Image.new('RGB', (40, 80)).save(buf, 'PNG')
    return buf.getvalue()


def isolated_decode(mode, raw, field=(), shape='any'):
    result = decoder.decode(mode, raw, field, shape)
    return result if mode in ('image','preview') else result.decode()


class Sources(unittest.TestCase):
    def setUp(self):
        worker = patch.object(app.sandbox.channel, 'process', isolated_decode)
        worker.start()
        self.addCleanup(worker.stop)
        from tempfile import TemporaryDirectory
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        gate = patch.object(app.core.security, 'DB', Path(tmp.name) / 'audit.db')
        gate.start()
        self.addCleanup(gate.stop)
        for source in app.core.registry.SOURCES:
            app.core.security.decide(source.key, app.core.security.fingerprint(source), 'chat')

    def test_off(self):
        for data in ('{', '{"enabled":false}', '{"enabled":true,"sources":[]}'):
            config = Mock()
            config.read_text.return_value = data
            get = Mock()
            self.assertEqual(w.resolve('anime', 'any', get, config), ('unavailable', None))
            get.assert_not_called()

    def test_fallback(self):
        get = Mock(side_effect=[('', b'bad'), ('', sample())])
        key, data = w.resolve('anime', 'any', get, ROOT / 'data/config/nexus/settings.example.json')
        self.assertEqual(key, 'alcy_mp')
        self.assertEqual(Image.open(BytesIO(data)).format, 'JPEG')

    def test_shape(self):
        with self.assertRaises(ValueError):
            w.normalize(sample(), 'landscape')

    def test_redirect(self):
        get = Mock(return_value=('https://invalid.example/a', b''))
        with self.assertRaises(ValueError):
            w.fetch(app.core.registry.SOURCES[0], get)
        self.assertEqual(get.call_count, 1)

    def test_budget(self):
        with self.assertRaises(ValueError):
            w.fetch(app.core.registry.SOURCES[0], lambda url: ('', b'x' * (app.adapters.transport.LIMIT + 1)))

    def test_json(self):
        source = app.core.registry.Source('test', 'anime', 'portrait', app.core.registry.SOURCES[1].url, ('data', 'url'), ('t.alcy.cc',))
        app.core.security.decide(source.key, app.core.security.fingerprint(source), 'chat')
        get = Mock(side_effect=[('', b'{"data":{"url":"/img"}}'), ('', sample())])
        self.assertEqual(w.fetch(source, get), sample())
        get.assert_called_with('https://t.alcy.cc/img')


class SimulatedController(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        control = patch.object(app.sandbox.channel, 'session', return_value=('offline-test', 8888))
        control.start()
        self.addCleanup(control.stop)


class Delivery(SimulatedController):
    async def test_receipts(self):
        plugin = app.NekoNexusPlugin()
        plugin.ctx = SimpleNamespace(_current_lanlan='小白')
        for receipt, expected in [({'submitted': True}, 'submitted'), (None, 'unknown'),
                                  ({'submitted': False}, 'rejected')]:
            plugin.push_message = Mock(return_value=receipt)
            with patch.object(gallery, 'resolve', return_value=('alcy_mp', sample())), \
                 patch.object(gallery, 'allowed', return_value={'alcy_mp'}):
                result = await plugin.share_wallpaper()
            self.assertEqual(result['status'], expected)
            plugin.push_message.assert_called_once()
            kwargs = plugin.push_message.call_args.kwargs
            self.assertEqual(kwargs['ai_behavior'], 'blind')
            self.assertEqual(kwargs['target_lanlan'], '小白')

    async def test_disabled_during_download(self):
        plugin = app.NekoNexusPlugin()
        plugin.push_message = Mock()
        with patch.object(gallery, 'resolve', return_value=('alcy_mp', sample())), \
             patch.object(gallery, 'allowed', return_value=set()):
            await plugin.share_wallpaper()
        plugin.push_message.assert_not_called()


class Followup(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from unittest.mock import AsyncMock
        self.p = app.NekoNexusPlugin()
        self.p.ctx = SimpleNamespace(_current_lanlan='小白')
        self.p._share = AsyncMock(return_value='submitted')
        self.ask = self.p.share_wallpaper

    async def test_override(self):
        await self.ask(theme='moe', shape='landscape')
        await self.ask(again=True, shape='portrait')
        self.p._share.assert_awaited_with('moe', 'portrait', '小白')

    async def test_no_leak(self):
        await self.ask(_ctx={'user_id': 1, 'channel': 'a'})
        for user, channel, role in [(2, 'a', '小白'), (1, 'b', '小白'), (1, 'a', '小黑')]:
            self.p.ctx._current_lanlan = role
            result = await self.ask(again=True, _ctx={'user_id': user, 'channel': channel})
            self.assertEqual(result['status'], 'no_history')

    async def test_failed_change(self):
        await self.ask(shape='portrait')
        self.p._share.return_value = 'rejected'
        await self.ask(again=True, shape='landscape')
        await self.ask(again=True)
        self.p._share.assert_awaited_with('anime', 'portrait', '小白')

    async def test_expiry(self):
        clock = Mock(return_value=0)
        self.p._conversation = app.core.conversation.Conversation(clock)
        await self.ask()
        clock.return_value = 600
        self.assertEqual((await self.ask(again=True))['status'], 'no_history')

    async def test_duplicate(self):
        import asyncio
        async def delayed(*args):
            await asyncio.sleep(0)
            return 'submitted'
        self.p._share.side_effect = delayed
        ctx = {'host_reply': {'call_id': 'abc'}}
        await asyncio.gather(self.ask(_ctx=ctx), self.ask(_ctx=ctx))
        await self.ask(_ctx=ctx)
        self.p._share.assert_awaited_once()
        await self.ask(again=True, _ctx={'host_reply': {'call_id': 'def'}})
        self.assertEqual(self.p._share.await_count, 2)

    async def test_unknown_remote_user(self):
        ctx = {'channel': 'group'}
        await self.ask(_ctx=ctx)
        self.assertEqual((await self.ask(again=True, _ctx=ctx))['status'], 'no_history')


class Gallery(SimulatedController):
    def setUp(self):
        super().setUp()
        self.plugin = app.NekoNexusPlugin()
        self.plugin.push_message = Mock(return_value={'submitted': True})

    async def test_invalid_count(self):
        with patch.object(gallery, 'resolve') as get:
            for n in (0, True, '3', 5):
                self.assertEqual((await self.plugin.share_wallpaper(count=n))['status'], 'invalid_count')
            get.assert_not_called()

    async def test_order_and_replay(self):
        data = [('a', b'1'), ('a', b'1'), ('b', b'2')]
        with patch.object(gallery, 'resolve', side_effect=data), patch.object(gallery, 'allowed', return_value={'a', 'b'}):
            for _ in range(2):
                result = await self.plugin.share_wallpaper(count=2, _ctx={'run_id': 'one'})
                self.assertEqual(result['submitted_count'], 2)
        self.plugin.push_message.assert_called_once()
        self.assertEqual([p['data'] for p in self.plugin.push_message.call_args.kwargs['parts']], [b'1', b'2'])

    async def test_partial(self):
        data = [('a', b'1'), ('b', b'2'), ('fetch_failed', None)]
        with patch.object(gallery, 'resolve', side_effect=data), patch.object(gallery, 'allowed', return_value={'b'}):
            result = await self.plugin.share_wallpaper(count=3)
        self.assertEqual(result['submitted_count'], 1)
        self.assertEqual(self.plugin.push_message.call_args.kwargs['parts'][0]['data'], b'2')

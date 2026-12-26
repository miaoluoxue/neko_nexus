import asyncio
import sqlite3
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock, patch

from test_wallpaper import app, gallery, w
from tools import sandbox

chat = app.adapters.chat


class Controller(unittest.TestCase):
    def test_timeout_cleanup_and_next_task(self):
        timeout = subprocess.TimeoutExpired('docker', 6)
        with patch.object(subprocess, 'Popen') as launch, patch.object(subprocess, 'run', side_effect=timeout) as remove:
            proc = launch.return_value.__enter__.return_value
            proc.communicate.side_effect = [timeout, (b'next', None)]
            proc.returncode = 0
            self.assertEqual(sandbox.execute('image', b'first'), b'')
            args = launch.call_args.args[0]
            proc.kill.assert_called_once()
            self.assertEqual(remove.call_args.args[0], ['docker', 'rm', '-f', args[args.index('--name') + 1]])
            self.assertEqual(sandbox.execute('image', b'second'), b'next')
            remove.assert_called_once()

    def test_heartbeat_recovers_from_lock(self):
        stop = Mock()
        stop.wait.side_effect = [False, False, True]
        queue = MagicMock()
        queue.__enter__.return_value.execute.side_effect = [sqlite3.OperationalError('database is locked'), None]
        with patch.object(sandbox.channel, 'queue', return_value=queue):
            sandbox.heartbeat(stop, 'live')
        self.assertEqual(queue.__enter__.return_value.execute.call_count, 2)
        self.assertLess(stop.wait.call_args_list[1].args[0], .45)


class Runtime(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        control = patch.object(gallery.channel, 'session', return_value=('live', 8888))
        self.session = control.start()
        self.addCleanup(control.stop)

    async def test_tunnel_failure_stops_source_fallback(self):
        source = SimpleNamespace(key='a', shape='auto', theme='anime')
        for stage in ('fetch', 'normalize'):
            with self.subTest(stage=stage), patch.object(w, 'available', return_value=[source, source]), \
                 patch.object(w, 'allowed', return_value={'a'}), patch.object(w, 'fetch') as fetch, \
                 patch.object(w, 'normalize') as normalize:
                (fetch if stage == 'fetch' else normalize).side_effect = ConnectionError
                push = Mock()
                self.assertEqual(await gallery.share_batch(push, 'anime', 'any', None, 2), ('offline', 0))
                fetch.assert_called_once()
                push.assert_not_called()

    def test_expired_redirect_does_not_request_again(self):
        get = Mock(return_value=('/next', b''))
        with patch.object(w.security, 'require'), patch.object(w, 'remaining', side_effect=[1, 0]):
            with self.assertRaises(TimeoutError):
                w.fetch(w.SOURCES[0], get)
        get.assert_called_once()

    async def test_disconnect_during_upload(self):
        async def upload(image, timeout):
            self.session.side_effect = ConnectionError
            return {'type': 'image'}

        host = SimpleNamespace(ctx=SimpleNamespace(images=SimpleNamespace(upload=upload)))
        push = Mock(__self__=host)
        with patch.object(gallery, 'resolve', return_value=('a', b'x' * 360001)), \
             patch.object(gallery, 'allowed', return_value={'a'}):
            result = await gallery.share_batch(push, 'anime', 'any', None, 1)
        self.assertEqual(result, ('offline', 0))
        push.assert_not_called()

    async def test_upload_vs_push(self):
        class Host:
            def push(self, **kwargs):
                return receipt(**kwargs)

        host = Host()
        receipt = AsyncMock(side_effect=ConnectionError)
        upload = AsyncMock(side_effect=ConnectionError)
        host.ctx = SimpleNamespace(images=SimpleNamespace(upload=upload))
        image = [b'x' * 360001]
        self.assertEqual(await chat.deliver(host.push, image, None), 'rejected')
        receipt.assert_not_called()
        upload.side_effect = None
        upload.return_value = {'type': 'image'}
        self.assertEqual(await chat.deliver(host.push, image, None), 'unknown')
        receipt.assert_awaited_once()

    async def test_batch_budget_and_reset(self):
        clock = Mock()
        clock.monotonic.return_value = 0
        images = iter([b'a' * 200000, b'b' * 200000])

        def resolve(*args):
            clock.monotonic.return_value += 5
            return 'a', next(images)

        async def upload(image, timeout):
            clock.monotonic.return_value += 1
            return {'type': 'image'}

        host = SimpleNamespace(ctx=SimpleNamespace(images=SimpleNamespace(upload=AsyncMock(side_effect=upload))))
        push = Mock(__self__=host)
        with patch.object(gallery, 'time', clock), patch.object(chat, 'time', clock), \
             patch.object(gallery, 'resolve', resolve), patch.object(gallery, 'allowed', return_value={'a'}):
            result = await gallery.share_batch(push, 'anime', 'any', None, 2)
        self.assertEqual(result, ('rejected', 0))
        self.assertEqual([c.kwargs['timeout'] for c in host.ctx.images.upload.await_args_list], [2, 1])
        push.assert_not_called()
        self.assertIsNone(chat.DEADLINE.get())

    async def test_upload_ignoring_timeout_is_cancelled(self):
        async def hang(*args, **kwargs):
            await asyncio.Event().wait()

        host = SimpleNamespace(ctx=SimpleNamespace(images=SimpleNamespace(upload=hang)))
        push = Mock(__self__=host)
        with patch.object(chat, 'remaining', return_value=.02):
            result = await asyncio.wait_for(chat.deliver(push, [b'x' * 360001], None), 1)
        self.assertEqual(result, 'rejected')
        push.assert_not_called()

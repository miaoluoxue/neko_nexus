import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from test_wallpaper import app

net = app.adapters.public_api
traffic = app.core.traffic


class HostAudit(unittest.IsolatedAsyncioTestCase):
    async def test_chat_tool(self):
        p = app.NekoNexusPlugin()
        p.ctx = SimpleNamespace(current_lanlan='小白')
        p._share = AsyncMock(return_value='submitted')
        def ctx(turn):
            return {'channel':'chat_tool','host_reply':{'call_id':'call_0','request_id':turn}}
        await p.share_wallpaper(theme='miku', _ctx=ctx('a'))
        await p.share_wallpaper(theme='miku', _ctx=ctx('a'))
        await p.share_wallpaper(again=True,shape='portrait',_ctx=ctx('b'))
        await p.share_wallpaper(again=True,shape='portrait',_ctx=ctx('c'))
        self.assertEqual(p._share.await_count,3)
        p._share.assert_awaited_with('miku','portrait','小白')
        p.ctx.current_lanlan='小黑'
        self.assertEqual((await p.share_wallpaper(again=True))['status'],'no_history')

    async def test_single(self):
        p = app.NekoNexusPlugin()
        p._share = AsyncMock(return_value='submitted')
        await p.share_wallpaper(theme='moe')
        await p.share_wallpaper(again=True)
        p._share.assert_awaited_with('moe','any',None)

    async def test_different_values(self):
        p=app.NekoNexusPlugin()
        p.push_message=Mock()
        ctx={'host_reply':{'call_id':'call_0','request_id':'a'}}
        with patch.object(app.entries.plugin,'invoke',new=AsyncMock(return_value={'summary':'ok'})) as inv:
            for city in ['上海','北京','上海']:
                await p.invoke_capability('weather',city,_ctx=ctx)
            self.assertEqual(inv.await_count,2)

    def test_parameters(self):
        traffic.outbound('/pic/123456789@2x.webp',{},media=True)
        traffic.outbound('/city',{'city':'101010100','author':'demo','keyword':'abc'},fixed=True)
        with self.assertRaises(ValueError):
            traffic.outbound('/city',{'city':'101010100'})
        self.assertFalse(traffic.valid_host('service.internal'))
        self.assertTrue(traffic.sensitive_name('api_key'))

    def test_expired_post(self):
        conn=Mock()
        def expire():
            net.EXPIRES.set(0)
        conn.connect.side_effect=expire
        bound=net.EXPIRES.set(None)
        try:
            with patch.object(net,'verify_exit',return_value='t'),patch.object(net,'connection',return_value=(conn,'t')),patch.object(net.channel,'session',return_value=('t',8080)),patch.object(traffic,'revision',return_value='x'):
                with self.assertRaises(TimeoutError):
                    net.send('sample.example.org','/query','POST',{},128)
                conn.request.assert_not_called()
        finally:
            net.EXPIRES.reset(bound)

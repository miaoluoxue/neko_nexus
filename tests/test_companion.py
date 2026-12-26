import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from test_wallpaper import app

coach = app.core.companion
services = app.entries.services
ROW = dict(name='城市天气', description='查询气象', capability='forecast', input='city', kind='json', id='demo', provider='weather')


class Companion(unittest.IsolatedAsyncioTestCase):
    def test_rain(self):
        self.assertEqual(coach.describe(ROW, '出门带伞吗')['scene'], 'rain')
        self.assertEqual(coach.describe(ROW, '要穿外套吗')['scene'], 'clothing')
        self.assertIsNone(coach.describe(ROW, '不用查天气，听我说'))

    def test_facts(self):
        reply = coach.response(ROW, '{"city":"上海","rain_probability_pct":0,"extra":"广告"}', 'rain')
        self.assertIn('骑车', reply)
        self.assertIn('不能推断', reply)
        self.assertIn('上海', reply)
        self.assertNotIn('广告', reply)
        self.assertIn('不够明确', coach.response(ROW, '20', 'weather'))

    async def test_listen(self):
        with patch.object(services, 'adapt') as adapt:
            result = await services.invoke('forecast', push=Mock(), scene='listen')
            self.assertIn('倾诉', result['summary'])
            adapt.assert_not_called()

    async def test_missing(self):
        with patch.object(services.api, 'active', return_value=[ROW]), patch.object(services.api, 'platforms', return_value={'weather':'demo.example.org'}), patch.object(services.security, 'permitted', return_value=True), patch.object(services, 'adapt') as adapt:
            result = await services.invoke('forecast', push=Mock(), scene='rain')
            self.assertIn('城市', result['summary'])
            adapt.assert_not_called()

    async def test_large(self):
        class Host:
            def push(self, **kwargs):
                self.payload = kwargs
                return {'submitted': True}
        host = Host()
        upload = AsyncMock(return_value={'type':'image', 'url':'/local/temp'})
        host.ctx = SimpleNamespace(images=SimpleNamespace(upload=upload))
        await app.adapters.chat.deliver(host.push, [b'x'*360001], '小白')
        upload.assert_awaited_once()
        self.assertEqual(host.payload['ai_behavior'], 'blind')
        self.assertEqual(host.payload['parts'][0]['url'], '/local/temp')

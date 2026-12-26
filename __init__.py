import asyncio
import inspect

from plugin.sdk.plugin import NekoPluginBase, Ok, neko_plugin, plugin_entry

from .conversation import Conversation, identity
from .wallpaper import allowed, resolve


MESSAGES = {
    'invalid_count': '每次可分享一至四张壁纸。',
    'no_history': '当前没有可沿用的选图条件，请询问想要哪类壁纸。',
    'unavailable': '没有符合要求的已启用图源，请勿自行更改主题或方向。',
    'fetch_failed': '图源暂时无法获取，未发图。',
    'invalid_image': '图片未通过校验，未发图。',
    'submitted': '壁纸已提交到聊天，未读取画面，不要描述具体内容。',
    'rejected': '宿主拒收图片，未送出。',
    'unknown': '暂时无法确认图片是否送达，不要重复调用。',
}


@neko_plugin
class NekoNexusPlugin(NekoPluginBase):
    @plugin_entry(
        id='share_wallpaper', name='分享壁纸', timeout=18,
        description='在聊天中分享一至四张随机二次元或萌系壁纸。手机选 portrait，电脑选 landscape。再来一张或换方向时传 again=true，只传变化的条件。不是自拍，不能按角色搜图。',
        input_schema={'type': 'object', 'properties': {
            'count': {'type': 'integer', 'minimum': 1, 'maximum': 4},
            'again': {'type': 'boolean'},
            'theme': {'type': 'string', 'enum': ['anime', 'moe']},
            'shape': {'type': 'string', 'enum': ['any', 'portrait', 'landscape']},
        }, 'additionalProperties': False}, llm_result_fields=['summary'],
    )
    async def share_wallpaper(self, theme=None, shape=None, again=False, count=1, **kwargs):
        if type(count) is not int or not 1 <= count <= 4:
            return Ok({'status': 'invalid_count', 'summary': MESSAGES['invalid_count']})
        if not hasattr(self, '_conversation'):
            self._conversation = Conversation()
        history = self._conversation
        scope, call = identity(getattr(self, 'ctx', None), kwargs.get('_ctx'))

        async def perform():
            prior = history.last.get(scope) if again else None
            if again and not prior:
                return 'no_history'
            old_theme, old_shape = prior[1] if prior else ('anime', 'any')
            choice = (old_theme if theme is None else theme, old_shape if shape is None else shape)
            target = scope[0] or None
            if count == 1:
                status = await self._share(*choice, target)
                sent = int(status == 'submitted')
            else:
                status, sent = await self._batch(*choice, target, count)
            if status == 'submitted':
                history.remember(scope, choice)
            return status, sent

        result = await history.once(scope, call, perform)
        status, sent = result if isinstance(result, tuple) else (result, 0)
        summary = MESSAGES[status]
        if status == 'submitted':
            summary = f'已提交 {sent} 张壁纸，未读取画面，不要描述具体内容。'
        return Ok({'status': status, 'submitted_count': sent, 'summary': summary})

    async def _share(self, theme, shape, target):
        status, _ = await self._batch(theme, shape, target, 1)
        return status

    async def _batch(self, theme, shape, target, count):
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 12
        found = {}
        budget = 5 * 1024 * 1024
        failure = 'invalid_image'
        for _ in range(count + int(count > 1)):
            try:
                remaining = deadline - loop.time()
                key, image = await asyncio.wait_for(asyncio.to_thread(resolve, theme, shape), remaining)
            except asyncio.TimeoutError:
                failure = 'fetch_failed'
                break
            if image is None:
                failure = key
                break
            if image not in found and len(image) <= budget:
                found[image] = key
                budget -= len(image)
            if len(found) == count:
                break
        if not found:
            return failure, 0
        # 发送前按来源复查开关，整组只提交一次。
        active = allowed()
        images = [data for data, key in found.items() if key in active]
        if not images:
            return 'unavailable', 0
        status = await self._deliver(images, target)
        return status, len(images) if status == 'submitted' else 0

    async def _deliver(self, images, target):
        try:
            result = self.push_message(source='neko_nexus', target_lanlan=target,
                                       visibility=['chat'], ai_behavior='blind',
                                       parts=[{'type': 'image', 'data': image, 'mime': 'image/jpeg'}
                                              for image in images])
            if inspect.isawaitable(result):
                result = await result
        except Exception:
            return 'unknown'
        flags = [result.get(k) if isinstance(result, dict) else getattr(result, k, None)
                 for k in ('ok', 'accepted', 'submitted')]
        if False in flags:
            return 'rejected'
        return 'submitted' if flags[-1] is True else 'unknown'

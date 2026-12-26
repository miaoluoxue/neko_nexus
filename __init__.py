import asyncio
import inspect

from plugin.sdk.plugin import NekoPluginBase, Ok, neko_plugin, plugin_entry

from .conversation import Conversation, identity
from .wallpaper import allowed, resolve


MESSAGES = {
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
        description='在聊天中分享一张随机二次元或萌系壁纸。手机选 portrait，电脑选 landscape。再来一张或换方向时传 again=true，只传变化的条件。不是自拍，不能按角色搜图。',
        input_schema={'type': 'object', 'properties': {
            'again': {'type': 'boolean'},
            'theme': {'type': 'string', 'enum': ['anime', 'moe']},
            'shape': {'type': 'string', 'enum': ['any', 'portrait', 'landscape']},
        }, 'additionalProperties': False}, llm_result_fields=['summary'],
    )
    async def share_wallpaper(self, theme=None, shape=None, again=False, **kwargs):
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
            result = await self._share(*choice, scope[0] or None)
            if result == 'submitted':
                history.remember(scope, choice)
            return result

        status = await history.once(scope, call, perform)
        return Ok({'status': status, 'summary': MESSAGES[status]})

    async def _share(self, theme, shape, target):
        try:
            status, image = await asyncio.wait_for(asyncio.to_thread(resolve, theme, shape), 12)
        except asyncio.TimeoutError:
            status, image = 'fetch_failed', None
        if image is not None:
            # 发送前复查开关，避免等待期间被禁用。
            status = await self._deliver(image, target) if status in allowed() else 'unavailable'
        return status

    async def _deliver(self, image, target):
        try:
            result = self.push_message(source='neko_nexus', target_lanlan=target,
                                       visibility=['chat'], ai_behavior='blind',
                                       parts=[{'type': 'image', 'data': image, 'mime': 'image/jpeg'}])
            if inspect.isawaitable(result):
                result = await result
        except Exception:
            return 'unknown'
        flags = [result.get(k) if isinstance(result, dict) else getattr(result, k, None)
                 for k in ('ok', 'accepted', 'submitted')]
        if False in flags:
            return 'rejected'
        return 'submitted' if flags[-1] is True else 'unknown'

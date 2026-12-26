from .services import invoke
import json

from .panel import dispatch
from ..core import companion, discovery, registry
from plugin.sdk.plugin import NekoPluginBase, Ok, neko_plugin, plugin_entry, llm_tool

from ..core.conversation import Conversation, identity
from ..capabilities.wallpaper.gallery import share_batch


MESSAGES = {
    'offline': '隔离控制器未就绪，未发送图片。',
    'quarantine': '图源尚未获得本机聊天许可，请主人检查安全审查。',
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
        description='在聊天中分享一至四张随机图片。原神 genshin、初音未来 miku、风景 scenery、头像 avatar、白底 white、七濑胡桃 kurumi、小狐狸 fox。手机选 portrait，电脑选 landscape。再来一张或换方向时传 again=true，只传变化的条件。不是自拍，不支持目录外角色。',
        input_schema={'type': 'object', 'properties': {
            'count': {'type': 'integer', 'minimum': 1, 'maximum': 4},
            'again': {'type': 'boolean'},
            'theme': {'type': 'string', 'enum': list(registry.THEMES)},
            'shape': {'type': 'string', 'enum': ['any', *registry.SHAPES]},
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
            choice = (old_theme if theme is None else theme,
                      (old_shape if theme in (None, old_theme) else 'any') if shape is None else shape)
            target = scope[0] or None
            if count == 1:
                status = await self._share(*choice, target)
                sent = int(status == 'submitted')
            else:
                status, sent = await share_batch(self.push_message, *choice, target, count)
            if status == 'submitted':
                history.remember(scope, choice)
            return status, sent

        result = await history.once(scope, call, perform, (theme, shape, again, count))
        status, sent = result if isinstance(result, tuple) else (result, 0)
        summary = MESSAGES[status]
        if status == 'submitted':
            summary = f'已提交 {sent} 张壁纸，未读取画面，不要描述具体内容。'
        return Ok({'status': status, 'submitted_count': sent, 'summary': summary})

    async def _share(self, theme, shape, target):
        status, _ = await share_batch(self.push_message, theme, shape, target, 1)
        return status

    @plugin_entry(id='manage_sources', name='接口管理', timeout=18, metadata={'agent_hidden': True},
                  input_schema={'type': 'object', 'properties': {'revision': {'type': 'string'},
                                                               'change': {'type': 'object'}}})
    async def manage_sources(self, revision='', change=None, **kwargs):
        return Ok(await dispatch(revision, change))

    @plugin_entry(id='find_capability', name='查找猫枢能力', description='当事实能帮主人做决定时，用短语找已授权能力，如带伞、穿衣、冷知识。仅倾诉或已有可用结果时不查。发现后用 invoke_capability，沿用本轮已知条件。',
                  input_schema={'type': 'object', 'properties': {'keyword': {'type': 'string'}, 'page': {'type':'integer','minimum':1}}},
                  llm_result_fields=['summary'])
    async def find_capability(self, keyword='', page=1, **kwargs):
        result = discovery.page(keyword, page)
        return Ok({'summary': json.dumps(result, ensure_ascii=False)})

    @plugin_entry(id='invoke_capability', name='使用猫枢能力', timeout=16,
                  description='用发现的能力编号与 scene 回答实际问题。例：明早骑车带伞吗，已知上海时只传上海和 rain。缺城市先问，倾诉不查。依据结果用自己的人格接话，不照读数据，不传原话或隐私。',
                  input_schema={'type': 'object', 'properties': {'capability': {'type': 'string'},
                                'scene': {'type':'string', 'enum':['general','listen', *companion.SCENES]},
                                'value': {'type': 'string', 'maxLength': 80, 'description':'只传已明确的最小查询值，不传原因或对话'}}, 'required': ['capability']},
                  llm_result_fields=['summary'])
    async def invoke_capability(self, capability='', value='', scene='general', **kwargs):
        scope, call = identity(getattr(self, 'ctx', None), kwargs.get('_ctx'))
        if not hasattr(self, '_services'):
            self._services = Conversation()
        async def perform():
            return await invoke(capability, value, self.push_message, scope[0] or None, scene=scene)
        result = await self._services.once(scope, call, perform, (capability, value, scene))
        return Ok(result if isinstance(result, dict) else {'summary': '执行未确认，请勿重复请求。'})

    @llm_tool(
        name='neko_nexus', reply_tail=True, timeout=20,
        description=(
            '主人的自定义生活能力与分享服务。询问现在能做什么、加了哪些功能时用 list。'
            '当主人提出具体查询、提到自定义说法或你不确定有没有对应服务时，用 find 加短语，如带伞、借书。'
            '目录随配置变化，未列出时不要编造。多项不明确时先问；知道编号后用 use，缺参数先看上下文。'
            '不要转发聊天原文、详细地址或隐私。只想倾诉时不查，已有结果时不要重复调用。用自己的口吻接话。'),
        parameters={'type':'object', 'properties': {
            'action': {'type':'string', 'enum':['list','find','use']},
            'keyword': {'type':'string', 'maxLength':80, 'description':'仅用于本地匹配的意图短语'},
            'page': {'type':'integer', 'minimum':1},
            'capability': {'type':'string', 'description':'仅填目录中明确匹配的能力编号'},
            'value': {'type':'string', 'maxLength':80, 'description':'所需的最小查询值，不要填整句'},
            'scene': {'type':'string', 'enum':['general','listen', *companion.SCENES]},
            'theme': {'type':'string', 'enum':list(registry.THEMES)},
            'shape': {'type':'string', 'enum':['any', *registry.SHAPES]},
            'count': {'type':'integer', 'minimum':1, 'maximum':4},
            'again': {'type':'boolean'},
        }, 'required':['action'], 'additionalProperties':False},
    )
    async def tool_nexus(self, action, keyword='', page=1, capability='', value='', scene='general',
                         theme=None, shape=None, count=1, again=False, _ctx=None, **_):
        if scene == 'listen' or companion.scene_for(keyword) == 'listen':
            return {'summary': companion.LISTEN}
        if action in ('list', 'find'):
            return discovery.page(keyword if action == 'find' else '', page)
        if action != 'use' or not capability:
            return {'summary': '请先用 find 查找能力编号，不执行管理操作。'}
        if capability not in discovery.lookup(''):
            return {'summary': companion.UNAVAILABLE}
        if capability == discovery.WALL:
            result = await self.share_wallpaper(theme=theme, shape=shape, count=count, again=again, _ctx=_ctx)
        else:
            result = await self.invoke_capability(capability=capability, value=value, scene=scene, _ctx=_ctx)
        return result.value

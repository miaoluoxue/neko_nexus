import asyncio
from time import monotonic


def identity(ctx, raw):
    raw = raw if isinstance(raw, dict) else {}
    reply = raw.get('host_reply')
    reply = reply if isinstance(reply, dict) else {}
    host = getattr(ctx, '_host_ctx', None)

    def field(*keys):
        for source in (raw, reply, ctx, host):
            for key in keys:
                value = source.get(key) if isinstance(source, dict) else getattr(source, key, None)
                if isinstance(value, (str, int)) and str(value).strip():
                    return str(value).strip()
        return ''

    role = field('lanlan_name', 'lanlan', 'current_lanlan', '_current_lanlan')
    user = field('user_id', 'actor_id', 'author_id', 'sender_id')
    channel = field('channel', 'platform')
    if channel in ('chat_tool', 'single', ''):
        channel = 'local'
    request = reply.get('request_id') or raw.get('request_id') or raw.get('run_id')
    call = reply.get('call_id') or raw.get('call_id')
    if not request and str(call).startswith('call_') and str(call)[5:].isdigit():
        call = None
    return (role, channel, user), (str(request or ''), str(call or '')) if request or call else None


class Conversation:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.last = {}
        self.pending = {}
        self.done = {}

    def remember(self, scope, choice):
        role, channel, user = scope
        if user or channel == 'local':
            self.last[scope] = (self.clock() + 600, choice)

    async def once(self, scope, call, perform, args=()):
        now = self.clock()
        for records in (self.last, self.done):
            for key, (expiry, _) in list(records.items()):
                if expiry <= now:
                    del records[key]
        if not call:
            return await perform()
        key = scope, call, args
        if key in self.done:
            return self.done[key][1]
        if key in self.pending:
            return await asyncio.shield(self.pending[key])
        # 重派只等候原始回执，不另起下载。
        result = asyncio.get_running_loop().create_future()
        self.pending[key] = result
        status = 'unknown'
        try:
            status = await perform()
            return status
        finally:
            self.pending.pop(key)
            self.done[key] = (self.clock() + 60, status)
            result.set_result(status)

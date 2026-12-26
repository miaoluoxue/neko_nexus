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

    role = field('lanlan_name', 'lanlan', '_current_lanlan')
    user = field('user_id', 'actor_id', 'author_id', 'sender_id')
    channel = field('channel', 'platform')
    call = reply.get('call_id') or reply.get('request_id') or raw.get('run_id')
    return (role, channel, user), str(call or '').strip()


class Conversation:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.last = {}
        self.pending = {}
        self.done = {}

    def remember(self, scope, choice):
        role, channel, user = scope
        if role and (user or channel in ('', 'local', 'single')):
            self.last[scope] = (self.clock() + 600, choice)

    async def once(self, scope, call, perform):
        now = self.clock()
        for records in (self.last, self.done):
            for key, (expiry, _) in list(records.items()):
                if expiry <= now:
                    del records[key]
        if not call:
            return await perform()
        key = scope, call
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

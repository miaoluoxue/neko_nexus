import inspect


async def deliver(push, images, target):
    try:
        result = push(source='neko_nexus', target_lanlan=target,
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

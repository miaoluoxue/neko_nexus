import inspect


async def deliver(push, images, target):
    try:
        parts = []
        ctx = getattr(getattr(push, '__self__', None), 'ctx', None)
        upload = getattr(getattr(ctx, 'images', None), 'upload', None)
        large = sum(map(len, images)) > 360000
        for image in images:
            if large and callable(upload):
                part = await upload(image, timeout=4.0)
                if not isinstance(part, dict) or part.get('type') != 'image':
                    return 'rejected'
                parts.append(part)
            else:
                parts.append({'type': 'image', 'data': image, 'mime': 'image/jpeg'})
        result = push(source='neko_nexus', target_lanlan=target,
                      visibility=['chat'], ai_behavior='blind', parts=parts)
        if inspect.isawaitable(result):
            result = await result
    except Exception:
        return 'unknown'
    flags = [result.get(k) if isinstance(result, dict) else getattr(result, k, None)
             for k in ('ok', 'accepted', 'submitted')]
    if False in flags:
        return 'rejected'
    return 'submitted' if flags[-1] is True else 'unknown'

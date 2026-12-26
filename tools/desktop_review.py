import ctypes
import json
import logging
from ctypes import wintypes
from types import ModuleType
import sys
from pathlib import Path

package = ModuleType('nexus_desktop')
package.__path__ = [str(Path(__file__).resolve().parents[1])]
sys.modules['nexus_desktop'] = package
from nexus_desktop.core import management, review
from nexus_desktop.adapters.trial import observe
from nexus_desktop.sandbox import channel


def confirm(row, scope):
    label = '仅本次 GET 取样，不授予长期许可' if scope == 'trial' else '聊天和测试' if scope == 'chat' else '仅测试'
    details = json.dumps(row['query'], ensure_ascii=True)
    path = row['path']
    if len(details) + len(path) > 650:
        return 'too_long'
    text = (f'是否授权「{label}」？只确认你刚发起的请求。\n\n'
            f'编号：{row["id"]}\n域名：{", ".join(row.get("hosts", [row["host"]]))}\n'
            f'请求：{row.get("method", "GET")} {path}\n固定参数：{details}\n'
            f'动态参数：{row.get("input") or "无"}\n返回类型：{row.get("kind", "image")}\n'
            f'配置指纹：{row["digest"][:16]}\n\n'
            '服务商能看到出口 IP 和请求参数。')
    text += ('仅访问一次，不跟随跳转，不发到聊天。' if scope == 'trial' else 'POST 可能改变远端数据。拒绝不会新增权限。')
    if len(text) > 1200:
        return 'too_long'
    native = ctypes.WinDLL('user32').MessageBoxTimeoutW
    native.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT, wintypes.WORD, wintypes.DWORD]
    native.restype = ctypes.c_int
    return native(None, text, '猫枢 · 本机联网许可', 0x104 + 0x30, 0, 30000) == 6


def listen(stop, token):
    review.prepare(token)
    while not stop.wait(.8):
        try:
            review.handle(token, management.snapshot, confirm, lambda: not stop.is_set() and channel.session()[0] == token, observe)
        except Exception as exc:
            logging.warning('本机确认不可用：%s', type(exc).__name__)
            return

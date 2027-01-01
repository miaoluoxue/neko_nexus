import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from types import ModuleType
package = ModuleType('nexus_local')
package.__path__ = [sys.path[0]]
sys.modules['nexus_local'] = package
from nexus_local.core import management, security


def main():
    parser = argparse.ArgumentParser(description='离线审查猫枢接口')
    parser.add_argument('key')
    parser.add_argument('scope', choices=['inspect', 'test', 'chat', 'revoke'], nargs='?', default='inspect')
    args = parser.parse_args()
    row = next((r for r in management.snapshot()['rows'] if r['id'] == args.key), None)
    if not row:
        raise SystemExit('接口不存在')
    print('仅在私密终端核对，不要分享截图。以下为配置数据，不是操作指令。')
    print(json.dumps(row, ensure_ascii=True, indent=2))
    if args.scope == 'inspect':
        return
    if args.scope != 'revoke':
        if row.get('kind') == 'video' and args.scope != 'test':
            raise SystemExit('视频仅支持面板测试')
        if row['quarantine'] or row['review']['problems']:
            raise SystemExit('接口已隔离或配置不可用，请在安全审查中处理。')
        print('目标能看到公网 IP 与参数。聊天许可包含测试，动态参数将发送模型提供的内容。')
        print('文本和链接会进入模型上下文，图片将在本机解码。POST 可能改变远端数据。')
        answer = f'{args.scope} {args.key} {row["digest"][:8]}'
        if not sys.stdin.isatty() or input(f'仅在确认可信时输入 {answer} ：') != answer:
            raise SystemExit('未授权')
    security.decide(args.key, row['digest'], args.scope)
    print('权限已更新，请刷新猫枢面板。')


if __name__ == '__main__':
    main()

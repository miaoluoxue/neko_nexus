import asyncio
import importlib
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]


def check(condition, label):
    if not condition:
        raise RuntimeError(label)
    print('PASS', label)


async def run(host, temp):
    src = temp / 'neko_nexus'
    src.mkdir()
    for name in ('__init__.py', 'plugin.toml'):
        shutil.copyfile(ROOT / name, src / name)
    for name in ('adapters', 'capabilities', 'core', 'entries', 'sandbox', 'static', 'data/packs', 'data/config'):
        shutil.copytree(ROOT / name, src / name, ignore=shutil.ignore_patterns('settings.json', '__pycache__'))
    manifest = tomllib.loads((src / 'plugin.toml').read_text(encoding='utf-8'))['plugin']
    sys.path.insert(0, str(host))
    import plugin.plugins
    import plugin.sdk.plugin as sdk
    check(Path(sdk.__file__).resolve().is_relative_to(host / 'plugin/sdk'), '宿主 SDK 源码')
    plugin.plugins.__path__.insert(0, str(temp))
    module, attr = manifest['entry'].split(':')
    app = importlib.import_module(module)
    cls = getattr(app, attr)
    check(Path(app.__file__).parent == src and issubclass(cls, sdk.NekoPluginBase), '清单入口加载')
    panel = src / manifest['ui']['panel'][0]['entry']
    html = panel.read_text(encoding='utf8')
    import re
    assets = re.findall(r'(?:src|href)="([^"]+)"', html)
    check(assets and all((panel.parent / name.partition('?')[0]).is_file() for name in assets), '面板资源')
    metas = {meta.id: meta for fn in vars(cls).values() if (meta := getattr(fn, '__neko_event_meta__', None))}
    check(set(metas) == {'manage_sources','share_wallpaper','find_capability','invoke_capability'}, '四个真实入口元数据')
    check(metas['manage_sources'].metadata['agent_hidden'], '管理入口隐藏标记')
    ctx = SimpleNamespace(plugin_id=manifest['id'])
    instance = cls(ctx)
    from plugin.sdk.plugin.llm_tool import collect_llm_tool_methods
    native = dict((meta.name, fn) for meta, fn in collect_llm_tool_methods(instance))
    check('neko_nexus' in native, '宿主原生工具可发现')
    check((await native['neko_nexus'](action='list'))['total'] == 0, '原生目录不暴露隔离来源')
    state = (await instance.manage_sources()).value
    check(state['rows'] and all(r['permit'] == 'blocked' for r in state['rows']), '默认隔离')
    from plugin.core.zmq_transport import pack_rpc_payload, unpack_rpc_payload
    reviewed = (await instance.manage_sources(revision=state['revision'], change={'action': 'review_all'})).value
    reloaded = (await instance.manage_sources()).value
    for payload in (reviewed, reloaded):
        check(payload['audit'] and unpack_rpc_payload(pack_rpc_payload(payload)) == payload,
              '含审查记录的面板结果通过宿主 MessagePack 往返')
    change = dict(action='global', value=False)
    saved = (await instance.manage_sources(revision=state['revision'], change=change)).value
    check(saved['enabled'] is False, '临时设置写入')
    instance = cls(ctx)
    check((await instance.manage_sources()).value['enabled'] is False, '重新实例化读取')
    stale = (await instance.manage_sources(revision=state['revision'], change=change)).value
    check('error' in stale, '拒绝过期版本')
    restored = (await instance.manage_sources(revision=saved['revision'], change=dict(action='global', value=True))).value
    check(restored['enabled'] is True, '恢复临时开关')
    check('rain' in metas['invoke_capability'].input_schema['properties']['scene']['enum'], '宿主可见出行情境')
    heard = await instance.invoke_capability(capability='lookup', scene='listen')
    check('倾诉' in heard.value['summary'], '倾诉分支不需要外部数据')
    check(json.loads((await instance.find_capability()).value['summary'])['total'] == 0, '无授权不暴露服务')
    check('没有可用来源' in (await instance.invoke_capability(capability='smoke')).value['summary'], '空能力拒绝调用')
    check((await instance.share_wallpaper()).value['status'] == 'offline', '控制器缺失时不发图')
    check((await instance.share_wallpaper(again=True)).value['status'] == 'no_history', '失败不写入会话')
    switched = (await instance.manage_sources(revision=restored['revision'], change=dict(action='direct', value=True))).value
    directory = await native['neko_nexus'](action='list')
    check(switched['direct'] and directory['total'] and unpack_rpc_payload(pack_rpc_payload(directory)) == directory,
          '开关模式下宿主能读取壁纸选项')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('请传入 N.E.K.O 源码目录')
    with TemporaryDirectory() as directory:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(directory).resolve()))

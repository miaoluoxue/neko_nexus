# 猫枢源码冒烟

在猫枢根目录打开 PowerShell，使用已经配置好的宿主 Python 3.11 环境：

```powershell
$hostRoot = 'E:\pythonxx\tkry\neko源码\N.E.K.O'
& "$hostRoot\.venv\Scripts\python.exe" -I -B tools\smoke_sdk.py $hostRoot
```

测试在临时目录复制当前插件代码、内置数据和面板，不使用真实用户设置、审查库、控制器或出口。按 plugin.toml 装载真实 SDK 和插件类，提供仅含插件 ID 的最小宿主上下文。检查入口元数据、静态资源、读写配置、重新实例化、拒绝旧版本写入、未授权发现与离线调用。任意一步失败则返回非零退出码。

这不是桌面端整体启动。后续需在 Windows 宿主核对插件管理器是否成功启动、面板 /runs 调用、猫娘工具选择、图片显示与角色隔离。联网验收另按 traffic.md 执行，不因测试放宽权限。

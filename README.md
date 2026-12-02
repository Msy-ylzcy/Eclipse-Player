# Eclipse Player

Windows 本地视频播放器，使用 Python 3.13、PySide6 Widgets 与预编译 `libmpv-2.dll`。不依赖浏览器 `<video>`、Electron，也不从源码编译 FFmpeg/libmpv。

## 安装与启动

直接从 GitHub Releases 下载 Windows 安装包 `EclipsePlayer-*-win64-setup.exe` 安装即可（内置独立运行时与 `libmpv-2.dll`，默认安装到当前用户目录，无需管理员权限，并可自动加入 Windows 右键“打开方式”菜单，卸载时自动清理）。

如需从源码运行或本地自行构建（要求 Windows x64、Python 3.13、PySide6）：

```powershell
python -m pip install PySide6 pyinstaller pillow
powershell -ExecutionPolicy Bypass -File .\scripts\get-libmpv.ps1
```

脚本下载并校验 x64 预编译包，将 libmpv 与同目录运行时 DLL 放入 `vendor\mpv\`。需要网络和 Windows `tar.exe`；归档下载大小上限为 190 MiB。项目不需要 Visual Studio、MSVC 或 Qt SDK。

本地构建独立 `dist\EclipsePlayer\EclipsePlayer.exe`（或一步编译 Inno Setup 安装包 `dist\installer\EclipsePlayer-0.2.0-win64-setup.exe`）：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build-exe.ps1 -RegisterOpenWith
powershell -ExecutionPolicy Bypass -File .\scripts\build-installer.ps1 -Version 0.2.0
```

如需单独注册或取消右键“打开方式”（仅写入当前用户 `HKCU`，无需管理员权限，也不覆盖现有默认播放器）：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\register-open-with.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\register-open-with.ps1 -Uninstall
```

源码方式调试启动：

```powershell
python .\main.py
python .\main.py "C:\Videos\sample.mkv"
```

`run-player-debug.cmd` 保留命令行日志，`run-player.vbs` 仍可无控制台从源码启动。播放器窗口先显示，再异步初始化 libmpv；硬件解码设为 `auto-safe`，硬解不可用时由 mpv 回退软件解码。

## 架构

```mermaid
flowchart LR
  user[用户输入] --> ui[PySide6 主线程与控件]
  ui -->|命令与 wid 窗口句柄| core[ctypes 播放后端]
  core --> mpv[预编译 libmpv]
  mpv -->|原生视频渲染| surface[Windows 视频窗口]
  mpv -. 事件线程发出 Qt Signal .-> ui
  ui -. 异步保存 .-> state[原子替换的 JSON 状态文件]
```

## 快捷键与操作

| 操作 | 输入 |
| --- | --- |
| 播放 / 暂停 | `Space`；点击视频画面 |
| 快退 / 快进 | `Left` / `Right` 短按，每次 5 秒；方向键为窗口级快捷键，不自动连发 |
| 临时倍速 | 聚焦视频区后按住 `Right` 超过 280 ms，使用所选 2x/3x；松开恢复按下前倍率 |
| 音量 | `Up` / `Down` 每次 5%；视频区滚轮每格 5%；范围 0–150% |
| 静音 | 点击“静音” |
| 全屏切换 | 双击视频区、`F11` 或点击右下角全屏按钮；`Esc` 退出全屏或取消当前进度拖动 |
| 打开媒体 | 点击“打开”，拖入媒体文件/文件夹，或右键视频 → 打开方式 → Eclipse Player |
| 精确定位 | 悬停进度轨预览时间；点击任意位置或拖动滑块（拖动时暂停并显示目标画面预览，松开恢复；拖动中按 `Esc` 取消并还原） |
| 速度与音高 | 点击底部 `1.00x` 按钮展开/收起倍速与音高抽屉；支持 `+` / `-` 步进（跨越 1.0x 自动吸附）、`1x` 重置、常用/自定义倍率 |

底部控件提供多音轨/字幕轨、外挂 SRT/ASS/SSA/VTT、字幕延迟、0.25x–4.0x 速度、常用倍率与自定义倍率；打开文件夹或多文件时顶部显示播放列表切换入口。音高保持默认开启，提供 `scaletempo2` 与 Rubber Band 算法；顶部偏好菜单中的“减少动态效果”会关闭 Qt 菜单/控件过渡并保存设置。

播放列表、断点续播和偏好设置保存到 `%APPDATA%\EclipsePlayer\playback.json`，通过后台线程以临时文件 + 原子替换写入。

## 项目结构

```text
app/
  main.py             # QApplication、CLI 路径解析与窗口入口
  main_window.py      # 暖炭黑/陶土色前端控件、快捷键与播放状态
  icons.py            # 高 DPI 矢量图标与 Eclipse 应用徽标
  widgets.py          # 自定义复选框、下拉箭头、无按钮数值框与音量轨
  win32_window.py     # Windows 10/11 原生深色标题栏与 AppUserModelID
  paths.py            # 源码/PyInstaller 冻结环境的运行时路径解析
  mpv_backend.py      # ctypes/libmpv、后台事件线程
  video_surface.py    # 原生 wid 视频面、自定义进度轨与 Win32 输入桥
  json_store.py       # 异步 JSON 状态存储
assets/
  eclipse.ico              # 多分辨率 Windows 应用图标
packaging/
  version_info.txt         # Windows 可执行文件版本与“打开方式”显示名元数据
  EclipsePlayer.iss        # Inno Setup 6 Windows 安装包脚本
  THIRD-PARTY-LICENSES.txt # 第三方运行时协议说明
scripts/
  get-libmpv.ps1           # 获取并校验预编译 libmpv 运行时
  generate-icon.py         # 生成多分辨率 eclipse.ico
  build-exe.ps1            # PyInstaller 一键打包独立 dist/EclipsePlayer/EclipsePlayer.exe
  build-installer.ps1      # Inno Setup 6 一键编译 Windows 安装包 setup.exe
  register-open-with.ps1   # 当前用户右键“打开方式”注册/卸载脚本
tests/
  smoke_test.py       # wid、原生输入桥、keep-open 冒烟测试
  ui_smoke_test.py    # 交互、变速、音高、轨道与断点续播回归
  json_store_test.py  # JSON 深快照、原子替换和快速关闭测试
  acceptance_test.py  # Windows 实测启动基准与格式/解码/滤镜矩阵
vendor/mpv/           # 本机下载的 libmpv 及相邻 DLL（不纳入版本控制）
dist/EclipsePlayer/   # 打包生成的独立可执行目录（不纳入版本控制）
```

## 测试

运行轻量回归：

```powershell
python .\tests\smoke_test.py
python .\tests\ui_smoke_test.py
python .\tests\json_store_test.py
```

Windows 桌面验收会临时生成 H.264、4K HEVC、VP9、FLV、TS、双音轨/ASS 测试素材，启动 5 个独立 `pythonw.exe` 基准进程，并在屏幕截图中确认首帧像素。随后使用可见原生窗口读取 libmpv 运行时属性：

```powershell
python .\tests\acceptance_test.py
```

素材在系统临时目录生成并在脚本结束时清理。测试窗口会短暂显示在桌面上。完整实测数据、缓存说明、问题修复与人工试听清单见 [阶段三验收报告](./docs/2026-12-02_acceptance-eclipse-player-report.md)。

## License

本项目自身源码采用 MIT License，详见根目录 `LICENSE`。运行依赖与 Windows 安装包内附带的 `PySide6`（LGPLv3）、CPython（PSF-2.0）以及预编译 `libmpv`、`FFmpeg`、`libass` 和 `Rubber Band` 均遵循各自上游开源协议，详见 `packaging/THIRD-PARTY-LICENSES.txt`。Git 源码仓库本身不提交第三方二进制文件。

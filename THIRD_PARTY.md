# 第三方依赖与 GPL-3.0 预审

本文件记录本地候选版本的依赖和待办，不授予 MyPlan 许可证，也不替代随二进制分发的许可证原文、声明或对应源码。判断基于安装包元数据、实际归档和上游条款。更换 Python、依赖或构建环境后须重新核对。

## 运行组件

| 组件 | 本地版本或来源 | 预审及发布条件 |
| --- | --- | --- |
| [CPython](https://docs.python.org/3.12/license.html) | 3.12.14 x64 | PSF 及所带第三方条款，保留完整许可和声明，逐项核实实际解释器来源 |
| [PySide6 Essentials、Shiboken6](https://doc.qt.io/qtforpython-6/licenses.html) | 6.6.3.1 | 可评估 GPLv3 路径。包元数据标 LGPL，不能仅凭元数据认定全部 DLL 已获授权 |
| [Qt](https://doc.qt.io/qt-6/licensing.html) | Qt6Core、Gui、Network、Svg、Widgets、平台、图像、样式和 TLS 插件 | 按实际模块确认 GPLv3 或 LGPLv3 条件，核对 Qt 内第三方声明、翻译、软件 OpenGL 组件 opengl32sw.dll。提供对应源码与构建材料。走 LGPL 路径时核实单文件打包下的可替换、重链接等要求 |
| [openpyxl](https://pypi.org/project/openpyxl/3.1.5/) / [et-xmlfile](https://pypi.org/project/et-xmlfile/2.0.0/) | 3.1.5 / 2.0.0 | MIT，保留版权及许可 |
| [defusedxml](https://pypi.org/project/defusedxml/0.7.1/) | 0.7.1 | PSF，保留声明 |
| [SQLite](https://www.sqlite.org/copyright.html) / libffi | sqlite3.dll / libffi-8.dll | SQLite 核心公有领域，libffi 采用 MIT 类条款，核对实际构建的许可文件 |
| [OpenSSL](https://openssl-library.org/source/license/) | 3.5.8，libcrypto 和 libssl 3 | Apache-2.0，按 [ASF 兼容说明](https://www.apache.org/licenses/GPL-compatibility.html) 可纳入 GPLv3 项目，保留声明 |
| [Microsoft 运行库](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files) | MSVCP140、VCRUNTIME140、UCRT 等 | 专有再分发条款。须确认分发资格、可分发文件范围和系统库例外适用性。无法确认时暂缓分发该二进制 |

## 构建与展示

- [PyInstaller 6.10.0](https://pyinstaller.org/en/stable/license.html) 采用 GPL-2.0-or-later 加打包例外，部分文件适用 Apache-2.0。使用未修改引导程序及默认图标。核实引导程序、默认图标和例外范围。pyinstaller-hooks-contrib 2026.11 的常规钩子采用 GPL-2.0-or-later，运行时钩子采用 Apache-2.0。
- 本地构建环境另有 altgraph 0.17.5、pefile 2024.8.26、setuptools 84.2.1、pip 25.0.1（MIT），packaging 26.4（Apache-2.0 或 BSD-2-Clause），pywin32-ctypes 0.2.3（BSD-3-Clause）。这些版本是本机构建记录，非跨环境锁定承诺。CI 用 GitHub 官方 checkout、setup-python、upload-artifact，在构建机上执行。
- 应用图标由 Qt 绘制或使用系统图标。截图采用系统字体渲染，未附带字体文件。参见 [Microsoft 字体 FAQ](https://learn.microsoft.com/en-us/typography/fonts/font-faq)。README 徽章通过 Shields.io 显示，应用运行不依赖该服务。

## 冲突与待确认事项

旧 Python 3.8 试构建收集了适用历史 OpenSSL / SSLeay 条款的 1.1 库，与纯 GPLv3 分发有兼容风险，已排除该产物。当前候选包检查阻止已知旧版 DLL。未发现直接 Python 依赖存在无条件阻断 GPLv3 的明确冲突。

正式发布前确认自有代码、名称及资源权属，选择 GPL-3.0-only 或 GPL-3.0-or-later。对最终构建锁定依赖、收集许可证原文及 NOTICE、匹配的 Qt 等源码与构建脚本并复核 Microsoft 运行库。尚未完成这些步骤，当前 EXE 仅供本机验证。

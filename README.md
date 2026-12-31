# MyPlan · 拾时，我的计划

[English](README_EN.md) · [工作簿架构](ARCHITECTURE.md) · [版本记录](CHANGELOG.md) · [参与贡献](CONTRIBUTING.md)

![Windows x64](https://img.shields.io/badge/Windows-x64-2563eb)
![Python 3.12](https://img.shields.io/badge/Python-3.12-375a80)
![PySide6](https://img.shields.io/badge/UI-PySide6-08786d)
![离线](https://img.shields.io/badge/data-local%20xlsx-28754c)
[![License: GPL-3.0-only](https://img.shields.io/badge/license-GPL--3.0--only-28664c)](LICENSE)

把一个项目拆成多级任务，在表格里安排时间，在树根视图里梳理分支，再把今天要做的事情放在桌面上。MyPlan 是中文 Windows 桌面应用，离线使用，无需账号、Office 或 WPS。

![摄影展和读书会的任务关系](docs/images/map.png)

## 开始使用

首发准备中，暂未提供公开下载。发布后请从本仓库 **Releases** 下载 Windows x64 构建和 SHA256SUMS.txt，解压后用 PowerShell 执行 `Get-FileHash .\ShishiEdit.exe -Algorithm SHA256`，核对一致后双击运行。单文件版无需安装 Python。

1. 首次在空白用户环境启动会创建「我的计划.xlsx」。在任务列输入名称并回车，再选中任务点「新增子级」。
2. 在「树形」「平铺」「树根视图」间切换。普通拖动树根节点只改画布位置，按 Shift 拖动会调整任务结构。
3. 单击状态设置执行情况。在流程窗口管理子任务、依赖、执行顺序和进度。可设置提醒、推迟或暂停提醒。
4. 从「视图 → 桌面挂件」打开挂件。点小手激活，点齿轮筛选或调整分支背景。锁定时可点击下方窗口。
5. 有系统托盘时关闭主窗口后仍可后台提醒。完全退出请用托盘菜单，程序退出后不再提醒。

![多级任务、流程入口与状态](docs/images/table.png)

| 桌面挂件 | 工作区 |
| --- | --- |
| <img src="docs/images/widget.png" width="310" alt="挂件任务区"> | 挂件按分支分色，独立筛选。表格与树根视图共享同一批任务。可在任务上关联文件、文件夹与网页，或在便利贴中记录纯文本。 |

截图均由 [实绘脚本](tools/screenshots.py) 使用虚构活动生成。安装后不附带这些任务。

## 保存与迁移

- 编辑自动保存到当前工作簿。默认位置为 `%LOCALAPPDATA%\ShishiReminder\我的计划.xlsx`。已有拾时用户会沿用原设置和工作簿。试用前请退出旧版并备份，隔离测试请用下方脚本。
- 「文件 → 导出完整Excel」会包含所有工作表、隐藏任务、提醒记录、视图和便利贴。到另一台电脑用「导入完整Excel」恢复为本机副本。直接打开则会编辑所选文件。
- 文件链接只保存引用，外部文件请另行迁移。保留隐藏页和 ID 列。不要公开真实工作簿、缓存、备份或截图中的路径。工作簿未加密。
- 提醒缓存、未完成写入的恢复日志和设备设置留在本机。请用程序正常退出或完整导出后迁移。

## 源码运行与打包

在 Windows x64 安装 Python 3.12 并将 python 加入 PATH。在项目根目录打开 PowerShell。首次安装依赖需要访问 PyPI。

```powershell
python --version
.\setup_env.bat
.\.venv312\Scripts\python.exe main.py
```

退出应用后构建并执行隔离测试。

```powershell
.\build.bat
.\.venv312\Scripts\python.exe tools\audit_exe.py
.\.venv312\Scripts\python.exe tools\smoke.py
```

输出为 `dist\ShishiEdit.exe` 和 `dist\SHA256SUMS.txt`。启动脚本优先运行已构建的 EXE。开发时直接运行 main.py。版本由 [VERSION](VERSION) 管理。标签构建仅生成候选附件，详见 [发布说明](docs/RELEASE.md)。

## 后续计划与贡献

首发前核实再分发材料，在干净 Windows 主机验证提醒、不同显示缩放与跨机恢复。后续优先维护工作簿兼容性和已有交互。请先阅读 [贡献指南](CONTRIBUTING.md) 和 [安全说明](SECURITY.md)。

## 开源许可

MyPlan 项目源码采用 [GNU 通用公共许可证第 3 版](LICENSE)（`GPL-3.0-only`），仅适用第 3 版。第三方组件遵循各自条款，见 [依赖与授权](THIRD_PARTY.md)。

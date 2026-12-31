# MyPlan · 拾时

[简体中文](README.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

![Windows](https://img.shields.io/badge/Windows-x64-2563eb)
![Python](https://img.shields.io/badge/Python-3.12-375a80)
![UI](https://img.shields.io/badge/UI-PySide6-08786d)
![Storage](https://img.shields.io/badge/data-local%20xlsx-28754c)
[![License: GPL-3.0-only](https://img.shields.io/badge/license-GPL--3.0--only-28664c)](LICENSE)

Plan a project in a worksheet, arrange its branches on a canvas and keep a filtered task list on your desktop. MyPlan runs offline on Windows with a **Chinese interface**. No account, Office installation or spreadsheet service is required.

![Task map for two fictional events](docs/images/map.png)

## Get started

No public build has been published yet. Once available, download the Windows x64 build and SHA256SUMS.txt from this repository's Releases. Extract the files and compare `Get-FileHash .\ShishiEdit.exe -Algorithm SHA256` with the supplied digest. Run ShishiEdit.exe directly. The standalone build includes Python.

1. A clean user profile starts with an empty workbook. Type a task name, press Enter and select 新增子级 to add children.
2. Switch between tree, flat list and map. Drag to move a map node visually. Shift-drag changes the task structure.
3. Use the status column and workflow window to manage progress, dependencies and execution order. Schedule, snooze or pause reminders.
4. Open 视图 → 桌面挂件. Click the hand to activate the widget and the gear to filter tasks or adjust colors. A locked widget passes clicks through.
5. With a system tray, closing the window can leave reminders running. Exit from the tray to stop them.

![Worksheet and workflow controls](docs/images/table.png)

<img src="docs/images/widget.png" width="300" alt="Desktop task list with colored branches">

You can attach links to files, folders and web pages, and keep plain-text notes. [Screenshots](tools/screenshots.py) show fictional projects rendered by the application. They are not installed as sample data.

## Storage and migration

Changes are saved automatically to the active workbook. The initial location is `%LOCALAPPDATA%\ShishiReminder\我的计划.xlsx`. Existing installations reuse the same profile. Exit older builds and back up your workbook first.

Use 文件 → 导出完整Excel to export all sheets including hidden tasks, history, reminders, notes and view settings. On another PC, 导入完整Excel restores a local copy. Opening a file directly edits that file. Keep internal sheets and IDs intact. Copy linked resources separately. Device preferences, recovery journals and caches remain local. Workbooks are not encrypted.

## Run and build

Install 64-bit Python 3.12 on Windows and add it to PATH. Run in PowerShell from the project root. Dependency installation needs PyPI access.

```powershell
.\setup_env.bat
.\.venv312\Scripts\python.exe main.py
```

Exit the application before building.

```powershell
.\build.bat
.\.venv312\Scripts\python.exe tools\audit_exe.py
.\.venv312\Scripts\python.exe tools\smoke.py
```

Find ShishiEdit.exe and SHA256SUMS.txt in dist. [VERSION](VERSION) controls the Windows metadata and tag check. Tag builds produce review artifacts only.

## Roadmap and licensing

Before release, review redistribution materials and test native reminders, display scaling and workbook migration on clean Windows systems. Compatibility is a maintenance priority. See [contribution guidelines](CONTRIBUTING.md), [security reporting](SECURITY.md) and [release notes](docs/RELEASE.md).

MyPlan source code is licensed under the [GNU General Public License, version 3 only](LICENSE) (`GPL-3.0-only`). See [third-party terms](THIRD_PARTY.md).

# 贡献指南 · Contributing

请先讨论方案，确保你有权按 [GPL-3.0-only](LICENSE) 提交代码。引入第三方内容时请注明来源和许可。请使用虚构数据，说明问题、最小复现步骤、预期结果、实际结果、Windows 和 Python 版本。安全问题按 [安全说明](SECURITY.md) 私下报告。

## 开发流程

按 [源码运行与打包](README.md#源码运行与打包) 建立 Python 3.12 环境。直接运行 main.py 会沿用当前用户的数据目录。用隔离测试或独立 Windows 测试用户开发。保持现有模块划分。Plan 是所有视图统一的写入入口。不要把缓存或独立配置当作业务数据源。

- 只提交与问题直接相关的修改、必要测试和文档。修改 UI 时用虚构数据，按需运行 `.\.venv312\Scripts\python.exe tools\screenshots.py`，检查截图中没有个人信息。
- 修改读写时执行 `.\.venv312\Scripts\python.exe -m unittest test_portable test_transfer`。其他改动按模块选取测试。打包后运行 tools/audit_exe.py 和 tools/smoke.py。
- 提交前核对 `git diff --cached --stat` 和实际内容。不要提交工作簿、缓存、日志、虚拟环境、个人路径或构建结果。依赖变更同步更新授权清单。

## 工作簿检查

1. 标明新增信息保存在哪个工作表或配置项。
2. 明确读取、校验和恢复路径。
3. 使用稳定 ID 并共享任务、视图和提醒状态。
4. 提供旧版默认值、升级前备份及失败保护。
5. 完整导出须保留隐藏、折叠和筛选掉的内容。
6. 在空目录中只用导出件验证恢复。
7. 确认无外部数据依赖，缓存可重建。

Discuss changes first and ensure you have the right to contribute code under [GPL-3.0-only](LICENSE). Use fictional fixtures, keep patches focused and report the exact tests run. Never include personal workbooks, local paths or third-party assets without verified rights.

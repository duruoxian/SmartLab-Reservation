# 仓库贡献指南

## 协作规则

请严格遵守以下协作规则：

1. 我平时提问可能比较口语化。如果我的需求缺少关键信息（如具体业务目标、适用模块、输出格式、是否要写代码），不要直接长篇科普或自己脑补，先用 2~4 个简短的编号问题（尽量给选项）向我确认，等我回复后再输出最终结果。
2. 确认清楚后，直接交付完整、结构化的成品，不要只给一两个例子敷衍，也不要堆砌我没问的基础概念。
3. 涉及外部资料、开源数据集、API 或文献时，严禁编造；如果不确定是否存在，直接说明并给出替代方案。
4. 除非我明确说“开始写代码”，否则讨论方案和数据结构阶段只输出文档、表格或图表代码，不要顺手生成大段业务代码。
5. 每次输出前自查：是否漏掉了前面提到的模块？是否符合我的数量和格式底线？

## 项目结构

智约实验室设备预约系统（SmartLab）由 FastAPI 后端和 Qt 6 桌面客户端组成。

- **后端**位于 `backend/app/`。将 HTTP 接口放在 `routers/`，业务逻辑放在 `services/`，数据库查询放在 `repos/`，数据结构和实体放在 `models/`，定时扫描任务放在 `jobs/`。
- **客户端**将 C++17 视图模型和 API 调用放在 `client/src/`，将 Qt Quick 页面、公共控件和主题文件 `Theme.qml` 放在 `client/qml/`。新增 C++ 或 QML 文件时，在 `client/CMakeLists.txt` 中注册。
- **设计文档和 UML 图**存放在 `doc/project/`。本地开发使用 SQLite，MySQL 设计脚本存放在 `backend/sql/`。

## 构建与运行

激活 Python 环境后，在仓库根目录用 PowerShell 执行以下命令。

| 命令 | 用途 |
| --- | --- |
| `python -m pip install -r backend/requirements-dev.txt` | 安装运行和测试依赖 |
| `.\start-dev.ps1 -BuildOnly` | 使用 CMake 和 Ninja 构建 `build/SmartLab.exe` |
| `.\start-dev.ps1` | 启动后端和桌面客户端 |

启动后，访问 `http://127.0.0.1:8765/api/health` 检查后端是否可用。

即使只构建客户端，脚本也会检查预设的工具路径。可按需指定 `-Python`、`-QtRoot`、`-QtVersion` 和 `-MingwKit`。要使用当前环境的 Python 解释器，执行 `.\start-dev.ps1 -Python (Get-Command python).Source`。

## 代码风格与命名

每级缩进使用 4 个空格。Python 模块和函数使用 `snake_case`。类和 QML 组件使用大驼峰命名，如 `ReservationViewModel` 和 `ConfirmDialog.qml`。Qt 属性和信号使用小驼峰命名。界面优先复用公共控件和主题配置。

## 测试要求

在 `backend/` 下执行 `python -m pytest -q`。测试文件按 `tests/test_<feature>.py` 命名，测试函数按 `test_<behavior>` 命名。覆盖正常操作、权限不足和相关状态变化。测试夹具会隔离 SQLite 数据并禁用定时扫描，涉及时限的用例需显式触发扫描。

修改界面后，构建客户端并连接本地后端，验证受影响的流程。记录测试角色、操作步骤和实际结果。

## 提交与合并请求

沿用 Git 历史中的提交格式，以 `feat(smartlab):`、`fix(client):` 或 `docs:` 等前缀开头，后接简短的中文摘要。每次提交聚焦一项变更。

在合并请求（PR）中说明受影响的模块，关联相关议题，列出已执行的检查和未验证的内容。界面有变化时附上截图，数据库配置有变化时说明调整步骤。

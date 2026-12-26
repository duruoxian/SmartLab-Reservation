# 智约·软件工程实验室设备预约管理系统（SmartLab-Reservation）

软件项目管理课程小组项目（第9组 · 指导教师：彭顺顺）。

面向学生、教师和实验室管理员，提供个人预约审批、设备领还、实验室后台、统计报表和学期教学设备保障。八模块开发联调使用 Windows 桌面客户端和本地 SQLite。实际测试见上级提交目录的八模块开发核对稿。

## 小组成员

| 姓名 | 职责 |
| :--- | :--- |
| 杜若贤 | 客户端程序单元设计、项目协调 |
| 冯春霖 | 后端模块设计、数据库设计 |
| 陈奕帆 | 校对与评审 |
| 杨宗霖 | 校对与评审 |
| 梁钊睿 | 校对与评审 |

## 技术栈

- **客户端**：Windows 10/11，C++17、Qt 6、QML / Qt Quick；构建要求 CMake 3.22+、Qt 6.2+，当前链接 Quick、QuickControls2、Network、Charts 和 Widgets。
- **后端**：Python 3.10+、FastAPI、SQLAlchemy、PyJWT；具体依赖以 `backend/requirements.txt` 为准。
- **数据库**：当前使用 SQLite 3；MySQL 8.0.16+ 建表脚本见 `backend/sql/smartlab_schema_mysql80.sql`，MySQL 实机联调待验证。
- **接口**：HTTP/JSON，受保护请求使用 `Authorization: Bearer <JWT>`；鉴权成功通过响应头 `X-SmartLab-Token` 滚动续签。

## 系统模块

| 模块 | 说明 | 当前状态 |
| :--- | :--- | :--- |
| M01 | 用户与权限 | 已有账号、资料、会话、恢复码和管理员角色管理实现 |
| M02 | 设备与实验室资源 | 浏览、检索、详情、14 天日历和教学限借 |
| M03 | 预约管理 | 提交、本人及设备冲突校验、自助取消和教学调课联动 |
| M04 | 审批与签到归还 | 教师待审优先、裁定、签到归还、违约与冻结 |
| M05 | 消息通知 | 本人收件箱、公告、自动提醒、教学反馈和免责取消通知 |
| M06 | 后台管理 | 台账、账号启停、审计与 Excel 导入 |
| M07 | 统计报表 | 组合筛选、柱状图、折线图、审批饼图、CSV 与 PNG |
| M08 | 教学资源 | 核对任课、学期计划、容量审核、统一领还与调课 |

SQLite 模型共 21 表，新教学表在本地开发库启动时创建。MySQL 脚本共 22 表，包含保留的 `t_password_reset`。已有 MySQL 库升级前须核对备份、版本及脚本末尾的 M08 建表段。

## 项目目录

| 目录 | 内容 |
| --- | --- |
| [backend/](backend/) | FastAPI 后端源码、依赖、测试及全量 MySQL 设计脚本 |
| [client/](client/) | Qt/QML 桌面客户端 |
| [doc/project/](doc/project/) | 五份编号正式文档、详细设计 Markdown 与 UML 源文件 |
| [doc/guides/](doc/guides/) | [模块化开发流程与登录实施指南](doc/guides/智约系统模块化开发流程与登录实施指南.docx) |
| [doc/templates/](doc/templates/) | 课程文档模板 |
| [doc/reference/](doc/reference/) | [第 9 组选题草案](doc/reference/9组项目.md) |
| [doc/project/archive/](doc/project/archive/) | 修订前原稿与备份，不作为当前正式设计依据 |

### 正式文档

以下文档于 2026-11-22 依据代码基线 `50fc4c5` 同步修订。文内保留原始编制日期、课程范围和交付目标，并区分当前实现、设计方案与待验证目标。本轮文档修订不构成项目测试、性能或生产部署验收。

1. [项目管理概述](doc/project/1.项目管理概述-第9组-杜若贤、冯春霖、陈奕帆、杨宗霖、梁钊睿.docx)
2. [需求说明书](doc/project/2.需求说明书-第9组-杜若贤、冯春霖、陈奕帆、杨宗霖、梁钊睿.docx)
3. [概要设计说明书](doc/project/3.概要设计说明书-第9组-杜若贤、冯春霖、陈奕帆、杨宗霖、梁钊睿.docx)
4. 详细设计说明书：[Word](doc/project/4.详细设计说明书-第9组-杜若贤、冯春霖、陈奕帆、杨宗霖、梁钊睿.docx) · [Markdown](doc/project/4.详细设计说明书-第9组-智约实验室设备预约系统.md)
5. [数据库设计说明书](doc/project/5.数据库设计说明书-第9组-杜若贤、冯春霖、陈奕帆、杨宗霖、梁钊睿.docx)

[整体 UML 源文件](doc/project/UML/智约系统整体UML.vsdx)作为既有设计资料保留。本轮未重绘，也未验证图形布局、连线与当前物理表结构一致。数据库页部分字段仍需同步，例如 `last_active_at` 与当前 `last_activity_at`；概念事件键与 `(event_id, recipient_id)` 物理唯一约束也需区分。当前实现以代码及正式文档的现状说明为准，MySQL 物理设计以 SQL 脚本为准。

## 本地运行

首次运行在仓库根目录准备 Python 3.11+ 虚拟环境；之后只需执行最后一行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\start-dev.ps1
```

脚本优先使用项目 `.venv`，其次使用 PATH 中的 Python。默认从 `C:\Qt` 中选择已安装 Qt Charts 的最新 Qt 6.2+ MinGW 64 位版本；CMake、Ninja、MinGW 优先检查 Qt Tools 下的默认路径，再查 PATH。可通过 `-Python`、`-QtRoot`、`-QtVersion`、`-MingwKit` 或 `-Port` 指定本机环境。脚本构建桌面程序并默认在 `127.0.0.1:8765` 启动 API，`/api/health` 返回 200 后才打开客户端；退出桌面程序后，本次启动的 API 会关闭。本地 SQLite 文件默认是 `backend/data/smartlab.sqlite3`。普通用户可在客户端注册学生或教师账号。

如需初始化管理员，执行 `.\start-dev.ps1 -CreateAdmin`，按提示设定密码和预留手机号。默认管理员工号是 `admin0001`。使用自定义工号时，在 `backend/` 中运行所用 Python 的 `-m app.seed_admin --user-no <工号>`。注册或初始化时会显示一次恢复码，请妥善保存。找回密码需要工号或学号、预留手机号和一次性恢复码；手机号不代表已完成短信验证。个人中心可用当前密码生成新恢复码。

单独构建客户端可运行 `.\start-dev.ps1 -BuildOnly`，产物在 `build/SmartLab.exe`。Windows Qt 构建使用临时英文路径，以兼容仓库处于中文目录的情况。

在其他机器上，将 `backend/requirements.txt` 安装到项目 Python 环境。调试后端时，从 `backend/` 运行 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8765`。健康检查和接口文档分别位于 `/api/health` 和 `/docs`。安装 `backend/requirements-dev.txt` 后可在 `backend/` 运行 `python -m pytest -q`。

个人中心展示违约次数和预约冻结状态。管理员在审批工作台查询和处置违约与实物占用。JWT 与服务端会话共同校验，默认空闲有效期为 30 分钟；当前没有独立 `/refresh` 接口或 `refresh_token`。默认 SQLite 开发进程使用临时 JWT 签名密钥，重启后需要重新登录。MySQL 联调通过 `SMARTLAB_DB_URL` 和至少 32 字节的 `SMARTLAB_JWT_SECRET` 配置；本项目未预设 MySQL 主机、库名或数据库账号。

## Excel 导入与教学演示

- 在项目 Python 环境安装 `backend/requirements.txt`，其中 openpyxl 用于读取 .xlsx。
- 后台管理的设备导入首行依次为 `equipment_code`、`equipment_name`、`lab_id`、`category_code`、`model`。实验室和类型须已存在。校验失败时，整批回滚并返回出错行。
- 管理员先在「教学资源」建立学期、核对任课。教师申报课次，经审核后日历自动限借。任课教师在上课期间统一领用，归还时间和状况按实物登记。
- 统计使用当前设备与开放配置估算服务时长。历史设备状态与开放配置快照待补。

真实型号、厂商规格来源与独立体验库的启动方式见[演示设备型号与来源](doc/reference/演示设备型号与来源.md)。

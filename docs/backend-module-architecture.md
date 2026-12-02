# 后端业务模块架构

更新日期：2026年11月28日

## 1. 目录组织

后端采用按业务模块组织的单体架构。应用在同一个 FastAPI 进程内运行，各模块共享数据库连接池，通过明确的服务调用完成业务衔接。

```text
backend/app/
├── main.py                    # 应用创建、生命周期、跨请求中间件、模块注册
├── database.py                # 数据层兼容导出入口
├── core/
│   ├── config.py              # 项目环境配置加载
│   ├── database.py            # Base、连接池、会话工厂
│   ├── model_registry.py      # ORM 实体注册
│   └── routes.py              # 健康检查与公开配置
├── common/
│   ├── context.py             # 应用实例的依赖容器和业务服务定义
│   ├── dependencies.py        # 事务、当前账号与管理员鉴权依赖
│   ├── identifiers.py         # 资源标识生成
│   ├── models.py              # 多模块共用的 resources 实体
│   ├── repository.py          # 按账号隔离的资源读写、关联删除顺序
│   └── storage.py             # 本地文件和 S3/MinIO 存储
├── integrations/
│   ├── llm.py                 # 结构化模型服务调用
│   ├── speech.py              # ASR、TTS 服务适配
│   ├── documents.py           # 文档提取与校验
│   ├── ocr.py                 # 本地 OCR
│   ├── legacy_doc.py          # DOC 转换
│   └── windows_conversion_job.py
├── modules/
│   ├── auth/                  # 注册、登录、会话、账号注销
│   ├── users/                 # 个人信息、头像、账号与密码修改
│   ├── resumes/               # 上传、解析、编辑、简历版本
│   ├── diagnosis/             # 简历诊断、能力画像
│   ├── jobs/                  # 岗位浏览、目标岗位、求职期望、摘要
│   ├── matching/              # 召回、核验、评分、匹配详情与快照
│   ├── interviews/            # 面试规划、出题、评分、语音与复盘
│   ├── materials/             # 材料识别、校验与简历对照
│   └── administration/        # 用户管理、题库导入、审计、采集管理
└── sources/                   # 岗位来源采集适配
```

现有采集、回填、管理员开户等命令行入口保留原命令位置，内部调用对应模块。启动入口继续使用 `uvicorn app.main:app`。

## 2. 模块内部职责

| 部分 | 职责 | 设置规则 |
| --- | --- | --- |
| `router.py` | 定义 HTTP 路径、请求参数、响应约定，接入鉴权及事务依赖 | 具有 HTTP 接口的模块设置 |
| `schemas.py` | 请求数据结构和输入校验 | 按接口使用的数据结构设置 |
| `service.py` | 执行业务流程、协调本模块算法与其他业务服务 | 按业务模块设置 |
| `repository.py` | 封装可复用的数据库读写 | 通用资源仓储放在 common；匹配快照仓储放在 matching |
| `models.py` | 定义本模块拥有的 ORM 实体、字段及关联 | 拥有独立表的模块设置 |

诊断和就业材料使用公共资源表保存版本化业务数据，直接复用公共资源仓储。它们不单独建立空的 models 或 repository 文件。

复杂算法按职责进一步拆分。简历模块包括 `content.py`、`structuring.py` 和 `profile.py`；岗位模块包括 `filters.py`、`roles.py` 和 `summaries.py`；模拟面试模块包括 `adaptive.py`、`engine.py`、`voice.py` 和 `question_bank.py`；管理员模块包括 `workspace.py`、`question_imports.py` 和 `audit.py`。

## 3. 请求与依赖流程

```mermaid
flowchart TD
    Main[main.py 应用组装] --> Context[AppContext 实例依赖]
    Main --> Router[模块 router]
    Router --> Deps[会话事务与权限依赖]
    Router --> Service[模块 service]
    Service --> Engine[本模块算法与业务规则]
    Service --> Repository[公共或模块 repository]
    Service --> Adapter[integrations 服务适配]
    Repository --> Models[模块 models]
    Models --> DB[(PostgreSQL / 测试 SQLite)]
```

每个应用实例独立持有会话工厂、文件存储、鉴权依赖和业务服务。服务间通过 `context.services.jobs` 等显式属性调用；接口函数不再互相调用来复用业务逻辑。

路由负责 FastAPI 参数提取，业务逻辑由 service 执行。数据库事务继续由请求依赖统一提交；乐观锁冲突返回 409。流式上传、渐进匹配、语音协调器和异步题库导入沿用原有事务及任务边界。

## 4. 数据实体归属

| 位置 | 实体 |
| --- | --- |
| common | Resource |
| users | User |
| auth | LoginSession |
| jobs | SharedJob、JobSyncRun、JobExpectation |
| interviews | VoiceSession、VoiceSubmission、InterviewQuestion、QuestionCatalogueLock |
| matching | MatchingArtifact |
| administration | AdminAudit、QuestionImport |

`core/database.py` 负责连接与声明基类，`core/model_registry.py` 负责完整注册实体。根目录 `database.py` 保留原有导出名称，供既有迁移和外部脚本使用。模块代码直接从实体所属位置导入。

本次重构保留原表名、字段、主外键及并发控制配置，不增加数据库迁移。用户资料、简历版本、诊断记录、匹配快照和面试记录继续使用原数据库内容。

## 5. 回归验证

`backend/tests/fixtures/architecture_contract.json` 保存重构前的接口与表结构；`test_modular_architecture.py` 核对路径、参数、响应结构、数据类型、主键、外键和可空属性，同时验证两个应用实例的账号与简历数据隔离。Pydantic 中两类同名 Requirement 的模块限定名称按迁移映射比较。

验证包括后端全量测试、前端单元测试、类型检查、构建和浏览器功能回归。

2026年11月28日验证结果：

| 验证项目 | 结果 |
| --- | --- |
| 后端全量回归 | 347 项通过，1 项 PostgreSQL 专项跳过 |
| 架构专项 | 4 项通过，覆盖接口与表结构、双实例隔离、组装入口边界、独立命令行实体注册 |
| 前端单元测试 | 42 项通过 |
| TypeScript 类型检查与生产构建 | 通过 |
| 浏览器全量回归 | 114 项通过 |
| 迁移代码静态检查、Python 编译、差异空白检查 | 通过 |

PostgreSQL 专项需要独立测试库，本次运行时 Docker 数据库服务未启动。其余数据库契约与业务回归使用隔离的 SQLite 数据库。

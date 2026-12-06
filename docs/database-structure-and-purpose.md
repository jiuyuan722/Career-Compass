# 数据库结构与数据用途说明

编制日期：2026年11月25日  
结构依据：`backend/app/core/database.py`、各业务模块的 `models.py`、`backend/app/common/models.py`、`backend/migrations/versions/` 及当前业务读写代码。

## 1. 数据库总体设计

系统以 PostgreSQL 为业务数据库，使用 pgvector 扩展保存岗位向量。账号、岗位、个人资源、面试状态、题库与匹配缓存都保存在同一数据库实例中。SQLite 用于隔离测试及部分开发兼容路径。

数据结构采用两种组织方式：账号、登录会话、共享岗位、求职期望、语音状态等使用专用表；简历、版本、诊断、目标岗位、面试和材料使用通用 `resources` 表，通过 `kind` 区分业务类型，通过 JSON `payload` 保存具体内容。

“郑州大学就业数据库”和“综合就业数据库”是业务上的岗位集合名称。当前实现用 `shared_jobs.payload.database_name` 标记来源集合，通过 `JOB_CATALOGUE_NAME` 选择展示范围，没有分别创建两套 PostgreSQL 数据库。

## 2. 表与用途总览

| 数据表 | 存储内容 | 主要用途 |
| --- | --- | --- |
| `users` | 账号、密码哈希、个人资料、角色与账号状态 | 登录、个人信息和管理员权限 |
| `login_sessions` | 登录令牌哈希、账号、到期时间 | Cookie 会话认证与退出登录 |
| `shared_jobs` | 共享岗位原文、来源、条件、摘要与匹配要求 | 浏览岗位、筛选、推荐与匹配 |
| `job_sync_runs` | 岗位同步任务状态与统计结果 | 采集更新过程跟踪 |
| `resources` | 简历、版本、诊断、目标岗位、面试、材料等 | 个人业务数据与历史快照 |
| `job_expectations` | 用户保存的求职筛选条件 | 应用期望、组合筛选与匹配 |
| `voice_sessions` | 语音面试状态、计时、连接与票据 | 语音会话控制、暂停与恢复 |
| `voice_submissions` | 回答提交标识与题号 | 回答幂等、防止重复提交 |
| `interview_questions` | 管理员题目、答案、要点及评分锚点 | 面试题库及冻结题目快照 |
| `question_imports` | 题库导入任务与逐条处理数据 | 文件识别、转换、失败修正与重试 |
| `question_catalogue_lock` | 题库并发控制记录 | 协调题库修改与去重操作 |
| `admin_audits` | 管理员、操作、目标与变更内容 | 管理操作追溯 |
| `matching_artifacts` | 向量、逐岗评分和推荐快照缓存 | 避免重复计算，保持结果一致 |
| `interview_memories` | 候选人跨场次薄弱指标、高频问题与场次计数 | 多智能体模拟面试跨场次记忆与针对性加权追问 |
| `job_vectors` | 共享岗位的 1024 维向量 | 语义召回与余弦距离排序 |
| `alembic_version` | 当前数据库迁移版本 | 数据库升级管理 |

其中前十三张业务表由 SQLAlchemy 模型声明，`job_vectors` 由 PostgreSQL 专用迁移创建，`alembic_version` 由 Alembic 管理。

## 3. 字段与物理结构

### 3.1 账号与登录

`users` 的 `id` 为 `VARCHAR(36)` 主键；`email` 为唯一的 `VARCHAR(254)` 登录标识，兼容当前账号登录流程；`name` 为显示姓名。`password_hash` 保存带随机盐的 PBKDF2-HMAC-SHA256 结果。`is_admin`、`enabled`、`must_change_password` 分别控制管理员权限、账号启停和强制修改密码。

`created_at`、`last_login_at` 保存注册及最近登录时间；`personal_info` 是 JSON，保存年龄、性别、毕业院校、学历层次等；`avatar` 是最大长度 200000 的字符串字段，保存前端头像编码内容。

`login_sessions` 以 `token_hash VARCHAR(64)` 为主键，`owner_id` 外键关联用户，`expires_at` 保存到期时间。浏览器 Cookie 携带原令牌，数据库只保存哈希。退出登录、修改密码和账号删除按业务规则清理相应会话。

### 3.2 共享岗位与采集任务

`shared_jobs` 字段如下：

| 字段 | 类型及约束 | 作用 |
| --- | --- | --- |
| `id` | VARCHAR(36)，主键 | 系统岗位标识 |
| `source_key` | VARCHAR(200)，唯一 | 来源去重与更新定位 |
| `created_at` | VARCHAR(40) | 首次入库时间 |
| `updated_at` | VARCHAR(40) | 最近更新标记 |
| `payload` | JSON，非空 | 完整岗位业务内容 |

岗位 `payload` 包含以下内容：

| 内容组 | 典型字段 | 用途 |
| --- | --- | --- |
| 岗位基础信息 | `title`、`company`、`location`、`salary`、`category` | 卡片与条件筛选 |
| 招聘条件 | `education`、`major`、`experience`、`industry`、`job_function` | 学历、专业、经验与行业筛选 |
| 原始内容 | `description`、`description_quality` | JD 阅读、原文证据与质量判断 |
| 来源信息 | `source`、`source_url`、`source_job_id`、`source_key`、`database_name` | 原站跳转、来源集合与采集去重 |
| 时间与状态 | `published_at`、`collected_at`、`last_checked_at`、`active`、`status`、`revision` | 发布筛选、上下架、版本与缓存失效 |
| 卡片摘要 | `card_summary` | 工作内容和任职要求概括，附原文依据、哈希、版本及状态 |
| 匹配要求 | `matching_profile` 及其哈希、版本、质量状态 | 匹配时直接读取结构化要求 |

`matching_profile` 中每条要求保存标签、来源原文、维度、重要性、客观条件及硬性条件；整体保存岗位类型与分类依据。档案状态为 `ready`、`insufficient` 或 `needs_review`。岗位内容变更后重新整理档案，匹配阶段不重复对全库调用 AI 提取要求。

`job_sync_runs` 保存 `id`、发起管理员 `initiated_by`、`status`、`started_at`、`completed_at` 和 JSON `result`，用于记录同步统计、成功失败等结果。

### 3.3 通用个人资源表

| 字段 | 类型及约束 | 作用 |
| --- | --- | --- |
| `id` | VARCHAR(36)，主键 | 资源标识 |
| `owner_id` | 用户外键，有索引 | 账号隔离 |
| `kind` | VARCHAR(30)，有索引 | 业务类型 |
| `source_key` | 可空 VARCHAR(200) | 来源去重或请求幂等键 |
| `parent_id` | 可空 VARCHAR(36)，有索引 | 业务父级关联 |
| `created_at` | VARCHAR(40) | 创建时间 |
| `payload` | JSON | 业务字段与快照 |
| `revision` | 整数，初始为 1 | 乐观并发校验 |

`owner_id + kind + source_key` 有联合唯一约束。`parent_id` 是应用层关联字段，没有数据库自引用外键；JSON 内的简历版本、岗位等 ID 也由业务代码验证和清理。

| `kind` | 存储内容 | 服务功能 |
| --- | --- | --- |
| `resume` | 简历名称、原文件键、原始文件名、手填标记 | 我的简历列表与原文件管理 |
| `version` | 简历全文、结构化内容、版本号、状态、原文映射、AI 状态、画像等 | 编辑、切换版本及各功能的统一简历输入 |
| `resume_completion` | 保存请求及成功结果 | 避免重试保存产生重复版本 |
| `expectation_save` | 批量期望保存请求与结果 | 求职期望保存幂等 |
| `resume_diagnosis` | 简历版本与快照、问题、优先级、引用和建议 | 诊断高亮、记录与内容复用 |
| `job` | 用户目标岗位、来源岗位 ID、JD 与来源快照 | 目标岗位管理、单岗匹配、面试 |
| `recommendation` | 推荐输入及岗位快照 | 既有推荐记录兼容 |
| `job_matching` | 简历快照、筛选条件、岗位分数、证据与规则版本 | 匹配列表、独立匹配详情和结果复用 |
| `report` | 既有单岗分析结果与双方快照 | 历史接口兼容 |
| `interview` | 场次、题目、回答、评分、快照和阶段状态 | 模拟面试与复盘 |
| `material` | 材料类型、原文、字段、依据、AI 状态、对照版本和文件键 | 学历、各类证书及实习证明管理 |

简历 `version.payload.content` 包括 `personal`、`education`、`work`、`projects`、`certificates`、`organizations`、`volunteering`、`skills`、`advantages` 和 `other`。经历通常包含标题、单位、角色、起止日期、学历、专业及描述；具体模块按结构化模型校验。

解析依据包含 `source_text`、`content_evidence`、`source_spans`、`source_ignored_spans`、`extraction_pages`；`protected_paths` 记录人工修改保护字段。`career_profile` 可随版本保存能力优势及发展方向。

### 3.4 求职期望

`job_expectations` 保存 `id`、用户外键 `owner_id`、`slot`、JSON `filters`、创建更新时间及 `revision`。同一用户槽位唯一，数据库检查 `slot` 在 1—5 之间，即每个用户最多五个期望。

`filters` 保存城市、意向岗位、工作性质、行业、职能、专业、学历、最低薪资和发布日期范围。应用期望只改变查询条件；匹配快照记录当次已解析条件，以支持同一简历在不同期望下分别复用结果。

### 3.5 面试业务数据与语音控制

`resources(kind=interview)` 保存：

- 场次绑定：`resume_version_id`、`job_id`、`resume_snapshot`、`job_snapshot`。
- 规则快照：`scoring_version`、`prompt_version`、`rubric`、`plan`、`question_snapshots`、`bank_snapshots`。
- 问答进度：`questions`、`topics`、`modules`、`turns`、`question_index`。
- 回答记录：问题、回答、回答 ID、评分阶段、证据、原始分及建议。
- 任务状态：`status`、`pending_question`、`pending_finish`、`pending_closing`、错误类型与脱敏提示。
- 复盘与退出：`final_assessment`、`summary`、`completion_reason`、`early_end`、`resumable`、累计时间。

内部参考答案和锚点保存在数据库，普通面试接口会过滤内部字段，不直接展示给学生。

`voice_sessions.interview_id` 既是主键，也是 `resources.id` 外键；`owner_id` 关联用户。`ticket_hash` 与 `ticket_expires` 管理 WebSocket 临时连接凭证。JSON `payload` 保存当前语音状态、连接标识、生成代次、累计计时、已播报题号、暂停检查点、临时转写和用量计数，`revision` 防止并发覆盖。

`voice_submissions` 采用 `interview_id + submission_id` 联合主键，并对 `interview_id + question_index` 设置唯一约束，保存已接收回答对应的 `turn_id`。提交重试不会生成重复回答。

已提交回答永久性写入场次问答记录；当前未提交转写属于临时会话内容，保存退出或异常恢复按业务规则清空。摄像头画面只在浏览器本地显示，当前流程不向数据库保存视频或完整音频文件。

### 3.6 题库、导入与管理员审计

`interview_questions` 保存题目 ID、创建更新时间、JSON 内容与 `revision`。题目内容包括模块、指标 ID、岗位关键词、知识点、题目、参考答案、参考要点和五档评分锚点；题目变更后，历史面试继续使用开考前快照。

`question_imports` 保存任务 ID、管理员 ID、文件名、状态、创建更新时间、JSON 处理内容及 `revision`。处理内容包含原始题答片段、逐条转换进度、成功题目和待修正问题，供管理员查看、修正与重试。具体输入格式由题库导入服务校验。

`question_catalogue_lock` 只有整数主键 `id` 和计数 `value`，用于题库修改的事务并发控制。

`admin_audits` 保存操作 ID、操作者 ID 与当时账号名、时间、动作、目标 ID 和 JSON 详情。操作者 ID 为普通字符串，不设置用户外键，使账号变化后仍可保留操作记录。

### 3.7 向量与匹配缓存

| `job_vectors` 字段 | 类型 | 用途 |
| --- | --- | --- |
| `job_id` | VARCHAR(36)，主键兼岗位外键 | 与共享岗位一一对应 |
| `content_hash` | VARCHAR(64) | 判断岗位文本是否改变 |
| `model` | VARCHAR(200) | 判断向量模型是否改变 |
| `embedding` | vector(1024) | 语义检索 |

岗位外键配置 `ON DELETE CASCADE`。表建立 HNSW 余弦距离索引；当前候选检索采用精确距离排序并过滤业务范围。表只在 PostgreSQL 迁移中创建。

`matching_artifacts` 使用 SHA-256 形式的 `key VARCHAR(64)` 主键，另有可空 `owner_id`、缓存 `kind`、创建时间与 JSON `payload`。`owner_id` 当前为有索引的字符串，没有用户外键，删除账号时由业务代码清理。

| 缓存 `kind` | 内容 | 节省的处理 |
| --- | --- | --- |
| `resume_vector` | 当前用户简历文本的向量 | 避免相同文本重复向量化 |
| `match` | 简历与岗位要求的逐项评分和证据 | 避免重复逐岗 AI 核验 |
| `recommendation` | 已完成的候选匹配结果 | 避免重复召回和评分 |
| `recommendation_snapshot` | 输入签名与最终资源 ID | 快速读取相同条件下的结果 |

缓存键结合账号、简历、岗位内容/版本、期望条件、模型与评分规则。内容变化后使用新键重新计算；旧记录可能继续存在，当前没有统一按时间自动清理的 TTL 任务。缓存用于复用，不是独立业务主数据。

## 4. 关系结构

```mermaid
erDiagram
    USERS ||--o{ LOGIN_SESSIONS : owns
    USERS ||--o{ RESOURCES : owns
    USERS ||--o{ JOB_EXPECTATIONS : saves
    USERS ||--o{ VOICE_SESSIONS : owns
    USERS ||--o{ JOB_SYNC_RUNS : starts
    RESOURCES ||--o| VOICE_SESSIONS : interview
    RESOURCES ||--o{ VOICE_SUBMISSIONS : interview
    SHARED_JOBS ||--o| JOB_VECTORS : embeds
```

以上图展示数据库外键。其他逻辑关系通过 JSON ID、`parent_id` 或快照实现：一个简历对应多个版本；版本对应诊断、匹配及面试；目标岗位可以引用共享岗位；材料可选择简历版本进行对照。读取时仍需进行账号与资源类型校验。

## 5. 为什么保存快照与版本

简历版本保存每次已确认的内容，便于恢复及解释历史结果。面试固定简历、JD、题库和评分规则快照，保证后续修改资料不改变当前场次。诊断与匹配保存当次证据及分数，使结果详情与卡片一致。

`revision` 是数据库并发更新序号；简历 `number` 是用户可见业务版本号；评分及提取的 `version` 是算法规则标识；岗位 `content_hash` 是内容变化标识。四者承担不同职责。

## 6. 数据库与文件存储的分工

| 数据 | 保存位置 |
| --- | --- |
| 账号、资料、简历文字、结构化字段、问答、分数、证据 | PostgreSQL |
| 岗位向量和匹配缓存 | PostgreSQL，向量使用 pgvector |
| 上传简历与就业材料原件 | 本地 `backend/data/files` 或 MinIO/S3 |
| 原文件路径关联 | 数据库 `file_key` 与 `filename` |
| OCR 模型权重 | 本地模型目录或后端容器文件系统 |
| 模型 API Key、数据库连接密码 | 后端环境变量或部署环境配置 |
| 摄像头实时画面 | 浏览器本地，不入库 |

原件下载经后端所有权校验。数据库备份不会自动包含本地原件或对象存储文件，因此恢复项目需要同时恢复数据库和对应文件存储。

## 7. 事务、删除和权限

个人资源查询按 `owner_id` 过滤，管理员接口另外验证角色。数据库外键保证明确关联记录的完整性；JSON 引用及 `parent_id` 由业务代码维护。

删除面试时，先删除 `voice_submissions`、`voice_sessions`，再删除场次资源。删除简历或目标岗位时，先识别关联面试，清理语音记录，再删除关联业务记录。删除简历不删除仅用于对照的就业材料；材料中的失效简历版本在界面提示重新选择。

删除账号时清理个人文件、语音记录、求职期望、通用资源、登录会话与个人匹配缓存，再删除账号。共享岗位与题库属于公共业务数据，不随普通账号删除。

`revision` 乐观锁和业务唯一约束用于检测冲突。文件存储与数据库分属不同系统，上传流程在数据库提交失败时清理新文件；运维备份和恢复需同步考虑两类存储。

## 8. 迁移与维护

数据库结构通过 Alembic 的 `0001`—`0011` 迁移维护，包括工作区、共享岗位、管理员角色、求职期望、语音面试、题库、管理员功能、头像、个人信息、pgvector 和匹配缓存/向量表。业务 JSON 内容的演进由服务逻辑和专用回填修复工具处理。

数据库升级执行 `python -m alembic upgrade head`。数据库迁移、批量岗位修复或跨库搬迁前备份数据库与原文件；SQLite 至 PostgreSQL 的迁移流程见 [本地 PostgreSQL 迁移说明](postgresql-local-migration.md)。

本文说明结构与用途，不列账号、密码、令牌、简历正文和真实个人数据。岗位及资源数量随使用变化，不作为固定结构约束。

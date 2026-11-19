# 岗位卡片摘要入库规则

## 内容和展示

卡片采用 A 版，分为“工作内容”和“任职要求”，每部分最多两条，正文使用相同字号、字重和行距。某部分没有原文依据时不展示该部分。原始 JD 完整保留，卡片摘要独立保存。

AI 只读取当前 JD，概括实际职责和任职要求，不添加经验年限、学历、技术、薪资等未记载的条件，不将任职要求归入工作内容。公司介绍、福利、联系方式不进入摘要。每条目标长度为 20 至 45 字，存储上限为 160 字；多出的完整条目仅保留前两条，不截断句子。每条保存摘要文字和连续原文引用；服务端验证原文引用确实出现在 JD 中后才能保存。

## PostgreSQL 保存结构

沿用 `shared_jobs.payload` 和个人目标 `resources.payload` 的 JSON 字段，增加 `card_summary`，无需修改现有表结构。该字段包括：

| 字段 | 内容 |
| --- | --- |
| version | 生成规则版本 `job-card-summary-v1` |
| hash | 规则版本、JD 和 JD 质量状态的 SHA-256 |
| status | pending、ready、failed、unavailable |
| duties | 工作内容数组，每条含 text、source |
| qualifications | 任职要求数组，每条含 text、source |
| attempts | 已处理批次数 |
| updated_at | 最近生成时间 |
| error | 失败代码或引用校验原因，不保存凭据 |

## 触发和一致性

所有使用项目数据库工厂的 ORM 岗位新增、批量导入、来源同步、管理员修改和个人目标保存，都在事务提交前检查摘要指纹。新 JD 标记为 pending；JD 或质量状态变化时清除旧摘要并重新排队；修改公司、城市、薪资等字段不重新调用模型。个人目标保存独立快照，来源修改不会改变个人目标。

后台任务每 15 秒检查待处理岗位，在数据库事务外调用 AI，每批最多十种不同 JD。相同 JD 共享同批生成结果。PostgreSQL advisory lock 保证同一数据库只有一个摘要生成任务运行，避免多个服务进程重复计费。保存结果时锁定岗位行并复核当前指纹；JD 已变化则丢弃过期结果。生成失败不阻塞岗位入库。

每批调用失败自动重试一次。仍失败保存 failed，不在后台无限重试；管理员可使用补齐命令的 `--retry-failed` 显式重试，最多累计四轮。失败岗位不展示旧摘要，也不将原文截断冒充 AI 摘要。缺失或异常 JD 标为 unavailable，不调用模型。

岗位列表接口直接返回已存摘要，浏览、翻页和卡片渲染均不调用 AI。前端仅展示 ready 状态。

## 存量补齐

### 当前 Codex 模型补齐

本次后续补齐由当前 Codex 模型读取 JD、生成职责与要求摘要，批量文件通过 `import_job_summaries` 导入，不调用项目 DeepSeek API。重复且原文引用一致的 JD 可复用已核验摘要。当前本地环境设置 `JOB_SUMMARIES_ENABLED=false`，关闭后台摘要付费生成；其他 AI 功能的模型设置不变。

```powershell
.\.venv\Scripts\python.exe -m backend.app.import_job_summaries 摘要文件.jsonl --sync-archives
```

每行须包含岗位 `id`、原始 `description`、`duties` 和 `qualifications`。每条摘要含 `text` 与连续原文 `source`。导入程序校验 ID 去重、字段结构、最多两条及引用，锁定岗位并检查 JD 是否一致；已完成记录不覆盖。修改前写入 `backend/data/backups/assistant-summaries-*.json`；备份保存失败则回滚。导入完成后可同步郑州大学、综合就业两个独立库，并复核来源键和 JD 指纹。

### 项目 API 批量生成命令

在项目根目录执行，读取根目录环境变量中的 PostgreSQL 和模型配置：

```powershell
.\.venv\Scripts\python.exe -m backend.app.backfill_job_summaries --limit 12000 --concurrency 8
.\.venv\Scripts\python.exe -m backend.app.backfill_job_summaries --limit 12000 --concurrency 4 --retry-failed
```

完成结果逐批提交，可中断后再次运行。ready 跳过，不重复计费。`--catalogue 郑州大学就业数据库` 可指定独立归档库；项目实际读取的应用数据库以根目录 `DATABASE_URL` 为准。本流程不采集岗位、不修改 JD、不删除账号或面试记录。

## 本次入库与验证（2026-11-18）

应用数据库共 9,807 条岗位，摘要处理就绪 9,797 条，失败及待补齐均为 0 条，异常 JD 跳过 10 条。郑州大学就业数据库就绪 4,797 条、跳过 10 条；综合就业数据库就绪 5,000 条。两个独立归档库与应用库的摘要字段逐条一致。

其中 4,633 条通过当前 Codex 模型阅读 JD 后生成或复用同文摘要并校验入库，本轮未调用项目 DeepSeek API。就绪记录中有 262 条原文仅包含公司介绍、福利、申请方式等，工作内容和任职要求数组均为空，前端省略摘要区域。10 条跳过记录的 JD 质量标记为 obfuscated，保留原始数据。

可重导入文件保存于 `backend/data/imports/assistant-job-summaries.jsonl`，剩余清单 `.scratch/assistant-summary-remaining.json` 为空数组。全部就绪摘要的 JD 指纹及连续原文引用校验通过；导入保留事务前备份，重复导入不覆盖已完成摘要。

验证结果：摘要与导入专项测试 14 通过；后端全量测试 307 通过、1 跳过；前端单元测试 34 通过，类型检查和构建通过，岗位浏览与来源跳转浏览器测试 4 通过。运行中的公开岗位接口前 3 页共 36 条均返回就绪摘要。测试进程使用 `AUTO_CREATE_SCHEMA=true` 创建临时测试数据库表。

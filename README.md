# 职途领航（Career Compass）

<p align="center">
  面向高校学生与应届毕业生的全链路智能求职准备平台：从简历解析、能力画像、岗位证据匹配与定向改写，到多智能体实时语音模拟面试与就业材料核验。
</p>

<p align="center">
  <img alt="Vue 3" src="https://img.shields.io/badge/Vue-3-4FC08D?logo=vuedotjs&logoColor=white" />
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-5.9-3178C6?logo=typescript&logoColor=white" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.121+-009688?logo=fastapi&logoColor=white" />
  <img alt="PostgreSQL + pgvector" src="https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white" />
  <img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-Multi--Agent-1C3C3C" />
  <img alt="MCP" src="https://img.shields.io/badge/MCP-FastMCP%20%2B%20ModelScope-6E40C9" />
  <img alt="RapidOCR" src="https://img.shields.io/badge/OCR-RapidOCR%20Local-FF6F00" />
</p>

---

## 项目演示

> **演示视频文件**：本地原视频 `职途领航演示视频.zip`（内含 `2026-11-20 19-38-56.mp4`，大小约 **332.8 MB**）超出 GitHub 单文件 100 MB 推送限制，未直接提交至 Git 仓库。  
> 在 GitHub 仓库页面编辑本 `README.md` 时，直接将压缩后的 MP4 拖入下方区块，或上传至 **GitHub Releases** 后替换下方链接，即可在仓库首页直接播放。

<!-- 将视频拖入 GitHub 编辑器生成的 https://github.com/user-attachments/assets/... 链接粘贴到此处即可原生播放 -->
> 🎬 **[点击查看完整功能演示视频（请替换为 GitHub Release / Attachment 视频链接）](https://github.com/jiuyuan722/Career-Compass/releases)**

**演示核心流程一览：**
1. **简历工作台**：上传 PDF / DOCX / DOC / 图片简历 → 本地 OCR + AI 结构化解析 → 原位编辑与能力画像 / 简历诊断。
2. **岗位探索与证据匹配**：配置多组求职期望并集筛选 → `pgvector` + BM25 混合召回与重排 → 流式呈现逐项原文证据评分与千岗千面简历改写建议。
3. **多智能体模拟面试**：设备检测 → 实时流式语音（ASR/TTS）互动问答 → 三层递进追问 → 5 模块 18 项指标证据复盘与跨场弱项记忆。
4. **就业材料核验与管理后台**：离线 OCR 识别学历/证书/实习证明并对照简历标红差异；管理员后台完成岗位审核、题库导入与审计追踪。

---

## 核心功能

| 模块 | 核心能力 |
| :--- | :--- |
| **简历工作台** | 支持 DOC / DOCX / PDF（含扫描件）/ TXT / PNG / JPEG 上传与拖拽；LibreOffice 隔离转换旧版 DOC；RapidOCR 本地离线识别；结构化分区编辑、版本历史、AI 简历诊断与职业能力画像 |
| **岗位推荐与匹配** | 共享岗位库与目标岗位管理；最多 5 组求职期望并集筛选；**`pgvector` 语义 + BM25/技能同义词归一化 RRF 混合召回** → `gte-rerank-v2` 重排 → **硬性条件冲突前置拦截** → 并发 LLM 原文证据核验与应届/社招权重计分；支持**千岗千面简历改写建议** |
| **多智能体模拟面试** | 基于 **LangGraph + 内外双层 MCP（`agent-v3`）** 的四角色协作（`Planner` / `Interviewer` / `Evaluator` / `Coach & Memory`）；支持三层递进追问（L1→L2→L3）、实体级项目防串项、5 模块 18 项指标原文证据评分、跨场次薄弱项记忆及 Qwen 实时流式语音交互 |
| **就业材料对照** | 学历、证书、实习证明 PDF/图片本地 OCR 识别 + AI 缺失字段补充；与已保存简历版本并排对照并标出差异项与官方核验入口 |
| **内部管理后台** | 岗位审核与批量状态变更、面试题库增删改与 Excel/Word/PDF 异步导入核对、学生账号管理与重置临时密码、全量操作审计日志 |

---

## 系统架构

```mermaid
flowchart LR
    Web["前端 Vue 3 + TypeScript<br/>(HTTP / NDJSON / WebSocket)"] --> API["后端 FastAPI 模块化服务<br/>(backend/app/modules/*)"]
    API --> PG["PostgreSQL + pgvector<br/>(业务数据 / 向量索引 / Checkpoint / 跨场记忆)"]
    API --> Storage["文件存储<br/>(本地目录 / MinIO S3)"]
    API --> OCR["本地文档与 OCR<br/>(RapidOCR / PyMuPDF / LibreOffice)"]
    API --> Agent["LangGraph 四智能体引擎<br/>(Planner / Interviewer / Evaluator / Coach)"]
    Agent --> InternalMCP["内部标准 MCP Server (/mcp)<br/>(题库 / 简历 / 岗位差距 / 历史记忆)"]
    Agent --> ExternalMCP["外部魔搭 Hosted MCP (SSE)<br/>(联网搜索 / Context7 权威文档)"]
    API --> Models["外部模型服务<br/>(DeepSeek / Ollama / 百炼 ASR·TTS·Embedding·Rerank)"]
```

---

## 技术栈

| 层级 | 核心技术 |
| :--- | :--- |
| **前端** | Vue 3 (Composition API)、TypeScript 5.9、Vite 8、原生 CSS 变量、Web Audio API / AudioWorklet、WebSocket、NDJSON 流式渲染、Vitest、Playwright |
| **后端** | Python 3.12+、FastAPI、Pydantic v2、Uvicorn、SQLAlchemy 2、Alembic、psycopg 3、HTTPX、WebSockets |
| **智能体与 MCP** | LangGraph (`StateGraph` + `PostgresSaver`)、LangChain Core / MCP Adapters、FastMCP（挂载 `/mcp`）、魔搭社区 Hosted MCP (SSE) |
| **文档与识别** | RapidOCR 3.10 + ONNX Runtime（离线 CPU 推理）、PyMuPDF、python-docx、olefile、LibreOffice Writer、openpyxl |
| **存储与检索** | PostgreSQL 17 + `pgvector` (HNSW)、SQLite（隔离测试）、MinIO / S3（boto3） |
| **模型服务** | DeepSeek（兼容 Ollama 本地模型）、阿里云百炼（`qwen-audio` 流式 ASR/TTS、`text-embedding-v4`、`gte-rerank-v2`） |

---

## 目录结构

```text
Career Compass/
├── backend/
│   ├── app/
│   │   ├── main.py                     # FastAPI 组合根：生命周期、中间件、路由与 /mcp 挂载
│   │   ├── core/                       # 环境加载、数据库引擎、ORM 注册、健康检查
│   │   ├── common/                     # AppContext、鉴权与事务依赖、ResourceRepository、文件存储
│   │   ├── integrations/               # DeepSeek/Ollama 客户端、百炼语音、文档抽取、OCR、旧版 DOC 转换
│   │   ├── mcp/                        # 内部 FastMCP Server（5 工具）与外部魔搭 SSE 客户端（含熔断降级）
│   │   └── modules/
│   │       ├── auth/                   # 注册、登录、Cookie 会话、账号注销
│   │       ├── users/                  # 个人信息、头像与密码管理
│   │       ├── resumes/                # 简历上传解析、结构化编辑、版本管理
│   │       ├── diagnosis/              # 简历诊断与职业能力画像
│   │       ├── materials/              # 就业材料 OCR、智能填充与简历对照
│   │       ├── jobs/                   # 共享岗位库、目标岗位、期望筛选、岗位摘要
│   │       ├── matching/               # pgvector+BM25 召回、技能同义词、硬冲突拦截、证据评分、千岗千面改写
│   │       ├── interviews/             # agent-v3 多智能体图、evidence-v2 引擎、实时语音 WebSocket、题库
│   │       └── administration/         # 后台岗位/用户/题库导入/审计工作台
│   ├── migrations/                     # Alembic 数据库迁移（0001 ~ 0012）
│   └── tests/                          # Pytest 单元、契约与集成测试
├── frontend/
│   ├── src/                            # Vue 3 页面组件、API 封装、工具模块与 Vitest 单测
│   └── tests/                          # Playwright 端到端测试
├── docs/                               # 架构设计、智能体技术报告、匹配设计、实时语音与测试文档
├── docker-compose.yml                  # PostgreSQL(pgvector) + MinIO + API + Web 一键编排
└── .env.example                        # 环境变量配置模板
```

---

## 快速开始

### 方式一：Docker Compose 一键启动（推荐）

1. 复制环境配置模板并填入所需模型密钥：
   ```powershell
   Copy-Item .env.example .env
   ```
2. 启动完整服务（PostgreSQL + pgvector、MinIO、后端 API、前端 Web，自动执行 Alembic 迁移与 OCR 模型准备）：
   ```powershell
   docker compose up --build
   ```
3. 浏览器访问 `http://127.0.0.1:5173/`。

### 方式二：本地前后端开发启动

1. **启动数据库（PostgreSQL + pgvector）**：
   ```powershell
   docker compose up -d db
   ```
2. **安装后端依赖、准备离线 OCR 模型并执行迁移**：
   ```powershell
   python -m pip install -r backend/requirements-dev.txt
   cd backend
   python -m app.prepare_ocr
   python -m alembic upgrade head
   python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```
3. **另开终端启动前端**：
   ```powershell
   cd frontend
   npm ci
   npm run dev
   ```
4. **创建内部管理员账号（可选）**：
   ```powershell
   cd backend
   python -m app.admin create admin
   ```
   > 管理员账号仅通过本地 CLI 创建，不开放公开注册；学生账号可直接在前端注册（密码至少 10 位）。

---

## 关键环境变量

完整模板见 [.env.example](.env.example)（`.env` 已被 Git 忽略，请勿提交真实密钥）：

| 变量名 | 默认值 / 说明 |
| :--- | :--- |
| `DATABASE_URL` | 留空时默认本地 SQLite；完整向量匹配与生产部署需配置 PostgreSQL + `pgvector` |
| `AUTO_CREATE_SCHEMA` | 本地开发 `true`，生产环境设为 `false` 并由 Alembic 管理迁移 |
| `AI_PROVIDER` / `DEEPSEEK_API_KEY` / `DEEPSEEK_MODEL` | 结构化模型配置（默认 `deepseek` / `deepseek-flash`，亦兼容 `ollama`） |
| `DASHSCOPE_API_KEY` | 阿里云百炼密钥，用于实时流式语音（ASR/TTS）与匹配向量/重排 |
| `INTERVIEW_ENGINE` | `agent-v3`（默认，LangGraph + MCP 多智能体）或 `evidence-v2`（兼容旧引擎） |
| `MCP_WEB_SEARCH_SSE_URL` / `MCP_CONTEXT7_SSE_URL` | 可选魔搭社区 Hosted MCP SSE 地址；留空或超时自动熔断降级 |
| `STORAGE_BACKEND` | `local`（本地私有目录）或 `s3`（MinIO / S3 私有桶） |
| `LIBREOFFICE_PATH` | 可选，用于将旧版 `.doc` 转换为 PDF 再解析 |

---

## 测试与质量验证

```powershell
# 后端单元测试与语法检查
python -m pytest -q backend/tests
python -m compileall -q backend/app

# 前端单元测试、严格类型检查与生产构建
cd frontend
npm test
npm run build

# 浏览器端到端回归测试（需先安装浏览器驱动）
npx playwright install chromium
npm run test:e2e
```

---

## 技术文档索引

- [模拟面试智能体（LangGraph + MCP）升级技术报告](docs/interview-agent-architecture-report.md)
- [后端业务模块架构](docs/backend-module-architecture.md)
- [当前技术栈与系统架构](docs/current-technology-stack.md)
- [数据库结构与用途说明](docs/database-structure-and-purpose.md)
- [简历与岗位匹配设计](docs/resume-job-matching-design.md)
- [实时语音面试接入说明](docs/realtime-voice-interview.md)
- [核心功能实现规则](docs/core-features-implementation-rules.md)

---

## 安全与隐私原则

- **强账号隔离**：所有简历、岗位、匹配报告、面试会话、跨场记忆及内部 MCP 工具均严格校验 `owner_id`，原文件仅支持鉴权下载。
- **凭证与会话安全**：密码采用随机盐 PBKDF2-HMAC-SHA256（600,000 次迭代）；会话使用 `HttpOnly` + `SameSite=Strict` Cookie；所有模型 API Key 仅驻留后端环境。
- **证据约束与脱敏**：匹配评分、面试评分与千岗千面改写均强制引用简历/回答原文，严禁编造经历；调用外部 MCP 前自动剥离手机号与邮箱等个人隐私信息。

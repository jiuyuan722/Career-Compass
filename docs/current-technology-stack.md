# 职途领航技术栈与系统架构

编制日期：2026年11月25日  
代码基线：`067afc8` 及当前工作区已实现的修复。

## 1. 系统架构

系统采用 Vue 前端、FastAPI 后端、PostgreSQL 数据库与外部模型服务组成的分层架构。浏览器负责页面交互、设备授权、音频采集播放及实时转写编辑；后端负责身份验证、资源隔离、文档解析、岗位检索、模型调用、评分计算和任务状态持久化。

```mermaid
flowchart LR
    U[浏览器 Vue / TypeScript] -->|HTTP / NDJSON| API[FastAPI / Uvicorn]
    U <-->|WebSocket 音频与控制事件| API
    API --> DB[(PostgreSQL + pgvector)]
    API --> F[本地文件或 MinIO / S3]
    API --> OCR[RapidOCR / ONNX Runtime]
    API --> LLM[DeepSeek 结构化模型服务]
    API --> DS[百炼 ASR / TTS / Embedding / Rerank]
```

## 2. 前端技术栈

| 技术 | 项目用途 |
| --- | --- |
| Vue 3、单文件组件、Composition API | 页面、业务工作台与组件状态管理 |
| TypeScript 5.9 系列 | 接口类型、组件参数与静态检查 |
| Vite、@vitejs/plugin-vue | 开发服务器、模块处理、热更新与生产构建 |
| 原生 CSS、CSS 变量、媒体查询 | 网站设计规范、响应式布局、字体与状态样式 |
| 自研 StyledSelect、SearchMultiSelect 等组件 | 下拉选择、搜索筛选与键盘操作 |
| Fetch、FormData、NDJSON | 接口调用、文件上传、解析进度与渐进匹配结果 |
| WebSocket、Web Audio API、AudioWorklet、MediaDevices | 语音面试、PCM 采集播放、设备检测与本地摄像头预览 |
| Vitest、Playwright、vue-tsc | 单元测试、浏览器流程验证与类型检查 |

前端使用 `App.vue` 组织功能入口和页面状态，不依赖独立的 Vue Router 或 Pinia。当前依赖清单中 Vue、Vite 等部分依赖声明为 `latest`，安装时的具体版本以 `frontend/package-lock.json` 为准。本机运行环境核对为 Node.js 24.22.1。

字体采用已确认的 A 方案：常规正文 15px、辅助文字最低 13px，优先使用微软雅黑等中文字体，正文与次要文字使用统一颜色变量；较大的标题和面试问题使用各自层级字号。

## 3. 后端技术栈

| 技术 | 项目用途 |
| --- | --- |
| Python、FastAPI、Pydantic | HTTP API、请求和模型输出校验、业务服务 |
| Uvicorn | ASGI 服务及 WebSocket 连接 |
| SQLAlchemy 2、psycopg 3 | ORM、事务、PostgreSQL 访问 |
| Alembic | 数据库结构迁移 |
| asyncio、线程池 | 后台面试阶段任务、阻塞模型调用、并行岗位核验 |
| HTTPX、websockets | 外部 HTTP 模型与百炼流式语音接入 |
| python-dotenv、python-multipart | 环境配置、表单与文件上传 |
| PyMuPDF、python-docx、lxml、olefile | PDF、Word 文本提取、旧版 DOC 校验 |
| LibreOffice Writer | 旧版 DOC 转为 PDF 后统一解析 |
| RapidOCR 3.10.0、ONNX Runtime 1.31.1、Pillow | 本地文字识别、模型推理和图片处理 |
| openpyxl | Excel 题库及相关表格导入 |
| boto3 | S3 兼容对象存储访问 |
| pytest、FastAPI TestClient | 规则、API、状态机与服务集成测试 |

本机 Python 核对为 3.14.7；后端 Dockerfile 基于 `python:3.12-slim`。部署环境和本机解释器版本分别管理，依赖范围见 `backend/requirements.txt`。

## 4. 数据存储

PostgreSQL 保存账号、登录会话、共享岗位、个人业务资源、面试题库、语音会话、提交幂等记录与匹配缓存。共享岗位和个人资源使用 JSON 载荷保存结构化业务内容；版本号用于并发更新校验。

`pgvector` 扩展提供岗位向量存储和余弦距离查询。普通岗位信息、岗位要求、向量与缓存均可保存在同一 PostgreSQL 实例中。向量表保存岗位 ID、内容哈希、向量模型名称和 1024 维向量，并建立 HNSW 余弦距离索引。当前匹配对筛选候选采用精确距离排序，避免近似索引过滤时遗漏候选。向量生成由外部 Embedding 服务完成。

SQLite 用于隔离测试及兼容开发工具。当前混合向量匹配路径要求 PostgreSQL 与 pgvector，不能直接用 SQLite 替代。

文件存储支持本地目录及 MinIO/S3 两种实现。数据库保存文件键及文件元信息，下载接口先检查当前账号的资源所有权，再返回文件。Docker Compose 中配置了持久化数据库卷和对象存储卷。

## 5. 模型与算法服务

| 能力 | 默认配置或实现 |
| --- | --- |
| 简历结构化、诊断、面试规划评分、匹配核验 | 统一 `llm.py`；默认 DeepSeek `deepseek-flash`，模型及地址可配置 |
| 本地模型兼容入口 | Ollama；具体业务支持范围由调用模块决定，智能简历增强路径优先使用 DeepSeek |
| 语音识别 | 百炼 `qwen-audio-3.1-asr-flash-streaming` |
| 语音合成 | 百炼 `qwen-audio-3.1-tts-flash`，默认音色 `anmingyuan_v3.1` |
| 文本向量 | 百炼 `text-embedding-v4`，1024 维 |
| 候选重排序 | 百炼 `gte-rerank-v2` |
| 本地 OCR | RapidOCR / ONNX Runtime |

上述名称为代码默认值，运行时可通过环境变量覆盖。API Key 仅保存在后端环境中。结构化模型输出经 Pydantic 校验，引用内容再经原文检查；匹配和面试的最终算术由程序完成。

面试采用任务分工式协调架构：规划、提问、证据评分、最终评分和辅导建议分别调用不同结构化提示，由 Python 协调器调度。当前未使用 LangGraph、LangChain，也没有让模型自行执行任意 SQL 的通用工具代理。数据库读取、写入和权限校验均由后端代码执行。

## 6. 部署方式

### 6.1 本地开发

当前项目通常以 Windows 本机 Vite（5173）和 Uvicorn（8000）运行前后端，PostgreSQL/pgvector 通过 Docker Desktop 容器运行。Docker Desktop 使用 WSL2 Linux 内核。Vite 将 `/api` 与 WebSocket 请求代理至后端。

### 6.2 现有 Docker 配置

`docker-compose.yml` 定义 `db`、`minio`、`storage-init`、`api`、`web` 服务。后端容器安装 LibreOffice 与中文字体、准备 OCR 模型，并在启动前执行 Alembic 迁移。现有前端容器运行 Vite 开发服务器。

项目目前没有 Nginx 配置。正式服务器可采用前端静态构建加 Nginx 反向代理的部署方式；现有 Compose 仍需要补齐当前语音及匹配相关环境变量、公开地址与 HTTPS 配置后，再做整套部署验证。

## 7. 身份与数据隔离

密码采用随机盐与 PBKDF2-HMAC-SHA256，迭代 600000 次。登录使用 Cookie 会话，数据库保存令牌哈希；Cookie 设置 HttpOnly 和 SameSite，Secure 由部署配置控制。个人简历、面试、材料和匹配详情按账号所有权访问；管理员接口单独验证管理员身份。

资源 revision 实现乐观并发控制；语音回答使用提交标识及题目唯一约束防止重复提交；删除简历、岗位或面试时先清理关联语音数据，再删除受外键引用的记录。

## 8. 源码入口

- 前端入口：`frontend/src/main.ts`、`frontend/src/App.vue`。
- 后端组装入口：`backend/app/main.py`；业务接口与逻辑：`backend/app/modules/`。
- 数据层：`backend/app/core/database.py`、各模块的 `models.py`、`backend/migrations/`。
- 模型适配：`backend/app/integrations/llm.py`、`backend/app/integrations/speech.py`。
- 文档识别：`backend/app/integrations/documents.py`、`backend/app/integrations/ocr.py`、`backend/app/modules/resumes/structuring.py`、`backend/app/modules/resumes/content.py`。
- 面试：`backend/app/modules/interviews/`，分别处理接口、业务流程、面试算法、语音和题库。
- 匹配：`backend/app/modules/matching/`；岗位筛选与摘要：`backend/app/modules/jobs/`。
- 测试：`backend/tests/`、`frontend/tests/` 及前端源码中的单元测试。

后端业务模块的职责与调用关系见 [后端业务模块架构](backend-module-architecture.md)。

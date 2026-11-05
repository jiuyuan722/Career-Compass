# 职途领航（Career Compass）

“职途领航”是一款面向高校学生的智能就业辅助平台，重点解决岗位信息分散、简历与岗位适配程度难判断、求职准备缺乏针对性等问题。

面向高校学生和应届毕业生的求职准备 MVP。已实现账号、持久化、真实文档抽取、简历版本确认、岗位要求管理、证据匹配、诊断、文本面试和历史报告。

## 本地运行

在项目根目录安装并启动后端：

```powershell
python -m pip install -r backend/requirements-dev.txt
cd backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

另开终端启动前端：

```powershell
cd frontend
npm ci
npm run dev
```

打开 [职途领航](http://127.0.0.1:5173/)，选择“用户登录”或“管理员登录”。用户可注册普通账号，无需邮箱；密码至少 10 位。管理员不开放注册。旧邮箱账号仍可作为账号登录。简历、岗位、报告和会话只对所属账号可见。

本地默认使用 SQLite（`backend/data/career.db`）与私有文件目录（`backend/data/files`）。重启进程不会重置数据。原文件只能通过登录后的 API 下载。数据库、原文件、密钥、测试产物均被 Git 忽略。

## 本地 OCR（简历与就业材料）

使用 RapidOCR 3.10.0 + ONNX Runtime 1.31.1 的 CPU 推理，首次安装依赖需要网络。使用项目虚拟环境安装与准备模型：

```powershell
# 项目根目录；已有 .venv 时跳过创建
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
cd backend
..\.venv\Scripts\python.exe -m app.prepare_ocr
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

准备命令复制 RapidOCR wheel 自带的三份模型到 `backend/data/ocr-models`，检查识别模型内嵌字典并记录 SHA-256。该目录不提交 Git；可通过 `OCR_MODEL_DIR` 指定绝对路径。识别请求校验模型并显式使用本地路径；文件缺失或损坏会提示准备模型，不在请求中下载。Docker 构建也会准备模型，但本次未验证 Docker 运行。

“我的简历”支持 PNG/JPEG，以及扫描和文字混合的 PDF；文字页直接提取，空文字页使用 OCR。上传后核对文字与求职期望再确认。“就业材料”有独立入口，可选择证书、协议或其他，上传 PDF/PNG/JPEG，核对全文、保存确认、重新识别未确认材料、下载原文件或删除。材料按账号隔离，删除账号也会清理材料文件。

材料字段只从明确标签提取姓名、单位或机构、材料名称、日期与编号，显示原文依据；同名字段多个候选保留。修改全文并保存会重新计算字段；识别记录保留原始页码、文字和置信度，不覆盖为手动修改后的内容。不识别印章真伪，不判断法律效力，也不将 OCR 置信度当作材料真实概率。

限制：每文件 5 MB、文字 40,000 字、PDF 最多 50 页，其中 OCR 页面最多 10 页；输入图片最多 1200 万像素，PDF 逐页按最长约 2 倍缩放渲染并限制像素。单个后端进程同时只运行一次 OCR 推理，忙时提示重试。密集表格、手写、模糊拍照和复杂版面的效果需用真实材料人工验收。部署完成后的识别无需外网，Ollama 的原有配置独立管理。

验证真实离线识别（需准备模型，Windows 测试使用本机黑体生成中文样例，不分发字体）：

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend/tests/test_ocr_materials.py
```

测试使用禁止 Python 网络连接的方式验证中文图片和扫描 PDF。浏览器端完整回归先激活 `.venv`，再按下方验证说明执行；测试服务使用隔离数据库，并读取上述本地模型目录。

## 使用顺序

1. 登录后进入“我的简历”。没有简历时展示“上传已有简历”和“自己填写”两个入口，不显示页面标题。上传支持 DOC、DOCX、PDF（含扫描件）、UTF-8 TXT、PNG 或 JPG/JPEG（最多 5 MB）及拖拽；自己填写仍先设置求职期望，再录入简历文本。已有上传简历会恢复分区编辑页，可通过“返回选择”导入新文件。
2. 上传后按个人信息、个人优势、期望职位、工作/实习、项目和教育经历分区核对；可添加证书、组织、志愿经历及技能。个人信息不设置当前求职状态。个人信息直接使用输入框、下拉及年月选择；其余区块保留编辑与取消。期望区块点击“完成”可单独同步，底部“立即查看”则统一保存当前简历和全部期望，再进入推荐。历史版本保留，解析失败仍可手动补录。
3. 在岗位推荐中浏览或搜索共享岗位，点击“添加为目标”；也可手动粘贴 JD。核对分类、必需性及原文引用后确认，用于分析。
4. 选择简历版本、岗位和分析方式，生成报告；查看逐项证据、信息不足项、维度分及诊断。
5. 选择文字或实时语音 AI 面试，围绕岗位和已确认简历动态提问，不预设题数，结束后统一查看复盘。语音面试需额外配置百炼，见[实时语音面试接入说明](docs/realtime-voice-interview.md)。
6. 在历史记录查看输入快照、继续面试，或导出匹配报告与面试复盘 JSON。

删除整份简历会一并删除全部版本、原文件和关联报告、面试。删除岗位会删除关联报告与面试。历史记录页提供账号及全部数据删除入口；其他数据保留至用户主动删除。

上传后的“核对并补充简历”直接编辑个人信息，其他分区按区块核对。未归类原文仅保留在解析依据中，页面不再提供“其他简历内容”，新的统一确认接口也不会把隐藏原文拼入分析正文。手动输入的可见正文和历史快照保持原有语义。底部推荐横幅会以一个事务同步期望、保存确认版本与期望快照；失败保留草稿，冲突可重新核对，响应丢失后重试不重复创建。站内切换保留当前草稿及编辑状态，分析栏目所选版本不会改变当前编辑对象；刷新／重新登录恢复最近保存的编辑页，未保存草稿不跨登录保留。

双入口页是简历流程的根页面，回到这里后不再显示返回已提交简历或历史步骤的按钮。只能从导入或手动填写入口继续；已有上传可点击“继续完善”，也可重新选择文件。同一会话内，两条路径分别保留简历文本和求职条件的修改，切换入口不会互相覆盖；正式提交后仍由服务端保存简历与版本。

## 求职期望与浏览岗位

岗位推荐首页分为两区：顶部求职期望、下方浏览岗位。首次进入浏览全部已发布有效岗位，搜索栏按岗位名称、单位和 JD 查找。每人最多保存五个求职期望，每个以一行概述卡片显示岗位、城市、工作性质、学历、薪资等条件；无期望时显示“请上传求职期望”。点击进入筛选，保存并应用，取消不修改模板。“清除期望筛选”只取消当前期望条件，“清空关键词”只取消关键词限制，两者可叠加使用。

城市、期望岗位、工作性质、行业和专业可多选，同项满足任一选项，不同条件须同时满足。期望岗位统一入口按 12 个大类展示 50 个标准岗位，同义名称归并，支持搜索、自定义关键词及多选；原始来源名称和职能保留。标准岗位使用版本化 ID 匹配标题，无法归类的标题再参考职能。旧期望的标题关键词和职能条件保留原义，已有职能条件可单独移除，不静默改写。本人学历、最低月薪为单选门槛，使用与其他条件一致的搜索下拉样式；各项均提供不限。工作性质可多选全职、实习，编辑页不再提供兼职和发布时间。旧期望保存时清除兼职和发布时间限制，取消编辑不改原记录；旧 API 和历史快照继续兼容。长选项支持搜索和虚拟列表，专业展示拆分后的独立名称，原始来源文本仍保留。

多组期望默认共同应用：每组内部的不同条件同时满足，各组结果取并集，按岗位 ID 去重后统一排序和分页，不把不同组的岗位、城市、薪资重新组合。无确认简历也可按同样规则浏览；选择已确认简历后，按字面证据排序并保存各组条件和输入快照。仍可编辑单组或清除当前筛选，通过“应用全部期望（并集）”恢复全部组。添加为目标会保存来源和 JD 快照，重复添加不会产生重复记录。

服务端保留求职期望列表、创建及按 ID 修改/删除，并增加 `PUT /api/v1/job-expectations` 原子保存整组集合：请求包含 `request_id`、原记录的 `base`（ID/revision）及最终 `items`（ID/filters），最多五组；相同请求可安全重试，过期基线返回 409。查询与推荐增加 `expectation_ids` 数组（GET 使用重复参数）实现并集，保留单个 `expectation_id` 和直接字段查询；引用期望时只叠加关键词，不混用直接条件。简历版本确认既支持旧的 name/text，也支持 name/content；content 是当前分区，服务端生成规范文本，并保留来源和期望快照。旧版本缺少 content 仍可读取。

本功能需要 Alembic `0004`。有迁移记录的现有环境停服备份后，在 backend 执行 `python -m alembic upgrade head`。过去通过自动建表建立、尚无迁移记录的旧库，需先核对实际结构再登记基线；本机已核实为 `0003`、备份后完成升级。不能仅靠自动建表为已有表增加字段。

## 郑大岗位库（试点）

管理员登录后仅进入“岗位审核”工作台，可搜索岗位、按状态筛选、分页核对、保存修改、审核通过、退回待审核和停用。学生账号不能访问管理员接口；管理员账号不能访问简历与匹配等学生功能。审核页面不提供采集入口。

在 backend 目录创建内部管理员：`python -m app.admin create admin`（交互输入密码，或通过 `CAREER_ADMIN_PASSWORD` 环境变量提供）。已有账号可使用 `python -m app.admin promote 账号`、`python -m app.admin revoke 账号` 授权或撤销角色。不会覆盖已有账号密码。数据库的历史 `email` 列暂时作为账号存储，API 接受新 `username` 字段并兼容旧 `email` 输入，不要求新用户填写邮箱。

一次性导入公开岗位：`python -m app.import_jobs --delay 0.25`。遍历两类导航的所有分页，按来源 ID 去重，保存一次性清单与进度；重复执行仅继续未完成的 JD，不安排定时采集。工作性质以卡片明示的“全职/实习/兼职/不限”为准，不依据导航名称推断。数据位于 `backend/data/career.db`，进度位于 `backend/data/imports/zzu-static-import-progress.json`。

本轮静态导入按用户决定默认审核通过，`review_method=initial_batch_default` 区别于人工审核。JD 取岗位详情段落，排除单位介绍；公开网页的特殊字体仅在字形与本地参考字体精确且唯一一致时恢复。默认参考 Windows 本地宋体，可通过 `ZZU_REFERENCE_FONT` 或 `--reference-font` 指定，不分发字体。无法完整还原的 JD 保留质量标记，不参与推荐排序。网页拒绝访问或分页结构异常时停止并标记导入未完成，既有记录保留。

**共享岗位库和郑州大学来源岗位默认开放**，已发布且有效的岗位可供学生检索。`SHARED_JOBS_ENABLED` 和 `ZZU_PUBLICATION_ENABLED` 可在需要时显式设为 `false` 停用。公开展示前应向郑州大学大学生就业创业指导服务中心确认数据使用范围。

学生推荐目前按简历与岗位要求的字面证据覆盖排序，不代表语义能力评估或录用概率。结果保存简历、岗位快照和来源链接。候选聚合数据或开源 JD 在未确认商业展示许可前仅作内部测试。

## 旧版 Word DOC 转换

“历史记录”提供独立的简历版本预览和编辑入口。预览保持历史内容只读，打开历史版本编辑时保留其他会话内草稿，保存产生新版本；已经提交的旧草稿不会被误当作该历史版本的新内容。

DOC 使用 LibreOffice 在本地转为临时 PDF，再进入现有文本提取／OCR。Windows 先安装 LibreOffice Writer，必要时在启动后端的终端配置：

```powershell
$env:LIBREOFFICE_PATH = 'C:/Program Files/LibreOffice/program/soffice.com'
$env:DOC_CONVERSION_TIMEOUT_SECONDS = '45'
```

也会自动查找 PATH、标准安装路径和项目 `.scratch/libreoffice/runtime/LibreOffice/program/soffice.com`。本机任务中准备的运行文件位于被忽略的 `.scratch/libreoffice/`，新机器需自行安装或配置转换器。Dockerfile 安装 LibreOffice Writer 与中文字体，容器不需要 Microsoft Word。

每次转换使用独立临时目录与禁止宏的用户配置；有总超时和输出大小限制，结束后清理自有进程及临时文件。原始 DOC 仍保留供下载。转换器缺失、加密、损坏或超时时明确报错，其他格式可继续使用。DOCX 支持正文、表格及现代／旧式文本框，兼容分支只读取一份，保留段落与换行；未增加其内嵌图片 OCR。就业材料的接受格式保持原状。

`POST /api/v1/resume-versions/{version_id}/complete` 是上传分区页的统一保存接口：提交 `request_id`、`resume`（现有确认字段）和 `expectations`（现有集合草稿结构），返回 `version` 与 `expectations`。同一账号的相同请求标识及内容可重放；不同内容复用标识、期望并发更新均返回 409。整个操作使用单一数据库事务，不调用 OCR 或模型；新版本只采用可见结构化字段。

## 真实模型与本地规则

默认是**本地规则**，页面明确标注：只检查完整要求表述在确认文本中的字面覆盖，不理解同义词。分数是证据覆盖分，不是就业能力分或录用概率；未提及保留“信息不足”，不据此推断能力缺失。

系统共用的模型客户端支持 DeepSeek 和原有 Ollama。上传文字取得后自动调用已配置的 DeepSeek 进行分区填充；匹配、随匹配生成的诊断、面试出题和反馈继续由“文本证据匹配／AI 辅助分析”选择。岗位推荐的硬筛选、并集、去重和规则排序保持不变。

项目下的多段描述归入对应项目；模型拆出的相邻描述片段只有来源归属明确时才合并。项目标题已明确但描述引用无效时，可保留同一项目在基础解析中有原文依据的描述；存在来源歧义时保留核对提示。

在项目根目录的 PowerShell 中配置 DeepSeek（密钥通过隐藏输入取得，不写进命令或代码）：

```powershell
$taskDeepSeekKey = Read-Host 'DeepSeek API Key' -AsSecureString
$env:DEEPSEEK_API_KEY = ([System.Net.NetworkCredential]::new('', $taskDeepSeekKey)).Password
$env:AI_PROVIDER = 'deepseek'
$env:DEEPSEEK_MODEL = 'deepseek-flash'
$env:DEEPSEEK_BASE_URL = 'https://api.deepseek.com'
$env:AI_TIMEOUT_SECONDS = '60'
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

正常启动后端会自动读取项目根目录的 `.env` 中的模型和语音配置，无需每次手动配置 Key；显式设置的进程环境变量优先。数据库连接在应用创建时确定，非容器部署仍需在启动前设置 `DATABASE_URL`；Docker Compose 会将 `.env` 传入容器。密钥不使用任何 `VITE_` 变量，前端配置接口只返回是否配置、提供商与模型名，不返回 Key。“已配置”不代表已经真实联调通过。

也可以从 `backend` 目录显式指定配置文件：

```powershell
..\.venv\Scripts\python.exe -m uvicorn app.main:app --env-file ../.env --host 127.0.0.1 --port 8000
```

`.env.example` 仅供填写示例，不保存真实密钥；`.env` 已被 Git 忽略。修改 `.env` 后重启后端以加载新配置。

后端依赖中的 `httpx[socks]` 包含 SOCKS 代理支持，兼容配置了 `HTTP_PROXY`、`HTTPS_PROXY` 和 `ALL_PROXY` 的环境。更新依赖后重启后端工作进程；仅重启自动重载器的父进程可能仍留下旧进程的依赖缓存。

保留 Ollama 原生 `/api/chat` 结构化输出兼容，使用时明确设置提供商：

```powershell
$env:AI_PROVIDER = 'ollama'
$env:OLLAMA_URL = 'http://127.0.0.1:11434'
$env:OLLAMA_MODEL = '替换为已安装的模型名'
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

若未显式选择提供商，已有 Ollama 配置且没有 DeepSeek Key 时兼容使用 Ollama，否则选择 DeepSeek。AI 模式把当前任务所需的简历、岗位或回答发送给选定模型服务；不在请求失败后静默切换提供商或伪装成规则成功。新面试固定开始时的提供商／模型，旧模型会话保留原 Ollama 语义。

简历模型失败时保留文件、原始文字和基础识别，并显示明确错误；模型没有有效抽取字段也显示失败，原文未写的字段留空。部分字段依据未通过则保留有效结果并提示核对。不再提供智能填充重试按钮，用户可手动补齐。保存、导航和刷新不重新请求模型。

`POST /api/v1/resume-versions/{version_id}/autofill` 需要登录并检查版本归属；无请求体，读取该版本原始文字，返回分区候选、来源位置、依据、求职意向候选和 AI 状态。它不新建确认版本、不覆盖服务器简历、不保存求职期望。普通上传和重新解析自动使用同一抽取逻辑；手动正文确认不触发额外付费抽取。具体响应结构见 FastAPI `/docs` 中的 `AutofillResult`。

AI 错误返回 `detail.code/message`：`not_configured/configuration/authentication/quota/rate_limited/upstream/timeout/empty_output/incomplete_output/invalid_output`，不透传上游错误正文。DeepSeek 每次调用有连接、读取和绝对截止时间；空白内容、非法结构、输出截断均不视为成功。AI 匹配／诊断失败不保存半份报告；反馈失败不推进面试题号，页面保留回答。

服务端检查简历及回答引用是否为连续原文；无效匹配引用降为信息不足。诊断草稿只摘录、重排已确认原文，不自由生成新成果。引用存在不保证模型判断正确，模型效果仍需真实样例人工评审。当前没有完成在线模型效果验收。

评分规则 `evidence-weighted-v1`：必需项权重 2、其他项权重 1；满足 1、部分满足 0.5、缺失与信息不足 0；加权平均换算 0–100。只生成存在要求的维度，另外展示可明确判断的要求占比。报告保存规则、模型、提示版本和输入快照。

## PostgreSQL 与私有对象存储

提供 PostgreSQL + MinIO + API + Web 的本地 Docker Compose 配置：

```powershell
docker compose up --build
```

Compose 自动执行 Alembic 迁移、创建私有存储桶，并使用独立数据卷。前端代理指向 API 容器，Node 使用 24。默认端口与本地服务相同，请先关闭本项目已启动的服务。数据库与对象存储集成的实际运行仍需 Docker 服务可用。

`.env.example` 列出了可选配置。Compose 会传入项目根目录 `.env`；直接启动的后端会自动读取其中的运行时配置，也可通过进程环境变量覆盖。非容器部署的 `DATABASE_URL` 需在启动前设置。不要提交真实 `.env`。共享部署前更换 Compose 开发口令，配置 HTTPS、`COOKIE_SECURE=true` 和 `ALLOWED_ORIGINS`。

非容器 PostgreSQL 配置使用 `DATABASE_URL=postgresql+psycopg://...`；然后在 backend 目录执行：

```powershell
python -m alembic upgrade head
```

生产环境设置 `AUTO_CREATE_SCHEMA=false`，由迁移管理表结构。本地首次启动默认自动建表。切换数据库不会自动搬运 SQLite 数据。

文件适配使用 `STORAGE_BACKEND=local` 或 `s3`。S3 需提供 `S3_ENDPOINT`、`S3_BUCKET`、`S3_ACCESS_KEY`、`S3_SECRET_KEY`，桶需事先创建并保持私有；`S3_PUBLIC_ENDPOINT` 是浏览器可访问的签名地址。所有原文件下载先验证用户归属，S3 链接有效期 60 秒。

## 验证

```powershell
python -m pytest -q backend/tests
cd frontend
npm test
npm run build
npx playwright install chromium
npm run test:e2e
```

DOC 集成测试需要先配置可用的 LibreOffice，会运行真实的中文旧 DOC 转换。`build` 包含严格 TypeScript 检查。端到端测试单独启动 8001/5174 服务、8012 本地 DeepSeek HTTP 替身及测试数据库，使用假 Key 和合成资料，不请求真实 DeepSeek。覆盖注册、上传、确认、智能填充错误、统一保存和编辑恢复、岗位要求、分析、诊断、导出、动态追问、刷新恢复、历史记录、手机导航及数据删除。测试前把项目虚拟环境的 Scripts 目录加入 PATH，确保测试启动的 Python 含后端依赖。

DeepSeek 集成测试通过实际本地 HTTP 请求验证请求格式、鉴权、业务结果、超时、额度、限流及非法响应；这验证的是本项目对上游契约的处理，不代表真实服务、真实 Key 或中文识别效果已验收。当前机器没有 Postman CLI，使用现有 pytest／Playwright 与 HTTP 替身，不宣称运行了 Postman simulation。真实联调需在本机配置 Key 后单独完成。

若使用本机已安装的 Chrome，可在 PowerShell 设置 `$env:PLAYWRIGHT_CHANNEL = 'chrome'` 后运行端到端测试，无需另行下载 Chromium。

## 当前范围

用户能力画像、材料真伪判定、研究生精准育人与就业继续保持规划状态。就业材料的本地文字识别与核对已接入。

本轮完成单岗位准备闭环、共享岗位库、求职期望、多条件检索和简历证据排序。pgvector、任务队列和规模化调度尚未实现；当前文档抽取与模型调用同步处理。未接入商业招聘平台，未实现自动投递、语音视频面试或材料真伪判定。当前认证是本地 MVP 账号体系，尚未接入学校单点登录、邮件找回或生产运维服务。

具体完成状态与验证边界见 [实施记录](docs/implementation-status.md)。

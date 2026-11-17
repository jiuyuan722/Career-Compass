# 本地 PostgreSQL 与 pgvector

本地数据库通过 `docker compose up -d db` 启动，容器启用重启策略。端口仅绑定本机127.0.0.1:5432，数据在Docker持久卷中。Windows重启后需确保Docker Desktop运行，不要删除数据卷。

根目录`.env`设置DATABASE_URL为PostgreSQL连接，AUTO_CREATE_SCHEMA=false；不提交凭据。现有SQLite文件保留用于回滚，实际切换以本地环境配置为准。

## 新环境迁移

1. 停止后端，避免迁移期间写入。备份SQLite及上传文件；数据库迁移不搬动上传文件。
2. 使用相同代码版本，将SQLite源库和空PostgreSQL目标库分别执行Alembic升级至head。迁移0010在PostgreSQL启用vector扩展，SQLite上为空操作。
3. 从backend目录执行 `python -m app.transfer_database --source data/career.db --backup-dir data/backups`；DATABASE_URL须指向已升级的空PostgreSQL库。工具先创建一致性备份，在事务中逐表复制并比较全部行内容；目标非空或校验失败时拒绝提交。
4. 验证数量和原文内容、vector扩展、登录、岗位与个人资源后，启动后端。保留SQLite备份。

## 回滚边界

停止后端后可将DATABASE_URL恢复为原SQLite地址再启动。切换后PostgreSQL新增的数据不会自动写回SQLite，不能直接回滚而丢弃新数据；应先导出并核对差异。

vector扩展就绪不表示已生成岗位向量，Embedding、混合召回与匹配评分仍需后续实现。普通测试保留SQLite以加快执行；数据转移集成测试通过TEST_POSTGRES_URL指定独立空测试库，禁止指向业务库。

若源库外键检查发现孤立记录，工具默认拒绝迁移。确认后可添加`--quarantine-orphans`，仅归档缺少面试或用户的旧语音记录：完整SQLite备份和同名`.orphans.json`均保留，源库不修改，目标库不导入这些孤立记录。其他类型外键异常仍必须手动处理。

本次实际迁入：5781条岗位、14个账号、104条个人资源、3个期望、14条会话、4条有效语音状态、8条有效语音提交、1条题库锁；5条孤立语音记录独立归档。全部迁入行的内容已逐表比较，不仅核对数量。

后端必须先加载根目录.env再创建数据库连接。本次修复了原先在lifespan中加载配置过晚的问题，避免已配置PostgreSQL却仍创建SQLite引擎。测试显式隔离本机模型凭据，不调用真实模型进行单元测试。

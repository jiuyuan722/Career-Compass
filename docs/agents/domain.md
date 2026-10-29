# 领域文档

Engineering skills 探索 codebase 时，应读取：

- 根目录的 `GLOSSARY.md`（如果存在）
- `docs/adr/` 中与你即将处理区域相关的 ADRs

如果这些文件不存在，静默继续。不要标记缺失；`/domain-modeling` 会在实际需要时创建它们。

这是 single-context repository：使用根目录 `GLOSSARY.md` 和 `docs/adr/`。

当输出命名 domain concept 时，使用 `GLOSSARY.md` 中定义的 term。如果输出与现有 ADR 矛盾，明确指出，不要静默覆盖。

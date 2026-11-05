## Agent skills

### Issue tracker

Issues and specs are stored as local Markdown files under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Use the default five triage labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, and `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

This is a single-context repository. Domain terminology belongs in `GLOSSARY.md` and architectural decisions belong in `docs/adr/`. See `docs/agents/domain.md`.

### Change workflow

- 每次代码改动完成以后，询问用户是否要创建一个 Git commit，便于回滚。
- 每次改动以后，都必须编写或更新相关测试，并在交付给用户以前，确保所有测试和验证全部通过。

避免不必要的次要标签，说明文字，辅助文案以及描述性文字冗余的微文案

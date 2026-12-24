---
name: git-commit
description: >-
  Commit and push using Conventional Commits. Triggers: `/git-commit`, commit,
  提交, push, 推送, 暂存, staged.
allowed-tools: Bash(git:*), Bash(python3:*)
metadata:
  author: shipmate
  version: "3.0.0"
  openclaw:
    emoji: "🌿"
    requires:
      bins:
        - python3
        - git
---

# git-commit

## Commit

1. Run `git status` and `git diff` (`--staged` if staged). Stop if empty.
2. Never stage secrets (`.env`, keys, tokens) or build artifacts.
3. One atomic commit per logical change. Split only unrelated topics.
4. Format: `<type>(<scope>): <subject>` + optional body (≤3 lines, ≤72 chars/line).
   - Types: `feat`, `fix`, `refactor`, `perf`, `docs`, `test`, `chore`, `ci`
   - Subject: imperative, no trailing period, EN ≤50 chars / ZH ≤25 chars
5. Record:

```bash
python3 scripts/shipmate_record.py commits --last <n>
```

## Push

1. Never force-push `main`/`master`.
2. Run `git push` (or `git push -u origin <branch>`).
3. On rejection, offer `git pull --rebase`; leave conflicts to the user.

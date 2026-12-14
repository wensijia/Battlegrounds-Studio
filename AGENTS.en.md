> [中文](AGENTS.md) · **English**

# AGENTS.md

## Project Goal

Build Battlegrounds Studio, a Windows-first local desktop application
that automatically records Hearthstone Battlegrounds games, analyzes
game events, creates full-match and short-form videos, and submits
finished videos for human review before publishing.

## Mandatory Rules

1. Read docs/ before implementing a feature.
2. Do not modify Hearthstone binaries, inject code, hook the game process,
   read process memory, or automate gameplay.
3. Use passive log reading and screen capture only.
4. Never publish without an explicit human approval record.
5. Never store credentials, cookies, or tokens in plaintext.
6. Every business record must be scoped to a profile.
7. Long-running work must run in workers, not in API request handlers.
8. All jobs must be persistent, idempotent where possible, and retry-safe.
9. Use adapters for OBS, game logs, LLM, TTS, FFmpeg, and publishing.
10. Do not invent game facts when logs or visual recognition are uncertain.
11. All AI outputs must be schema-validated.
12. Preserve raw recordings; generated assets must use separate paths.
13. Do not silently delete user files.
14. Do not use unlicensed music or third-party assets.
15. Do not claim Bilibili upload is supported until official permissions
    and an end-to-end test have verified it.

## Development Workflow

1. Inspect repository and existing implementation.
2. Read relevant docs and identify acceptance criteria.
3. Write a short implementation plan.
4. Implement one vertical slice at a time.
5. Add unit and integration tests.
6. Run formatters, linters, type checks, and tests.
7. Update docs and changelog.
8. Report changed files, commands executed, test results, and known gaps.

## Backend

- Python 3.12+
- FastAPI, SQLAlchemy 2, Alembic, Pydantic 2
- pytest
- Type hints required for public functions
- Use dependency injection for adapters
- Avoid global mutable state

## Frontend

- Vue 3, TypeScript, Vite, Pinia
- Strict TypeScript
- Reusable components
- API calls must go through typed service modules
- Loading, empty, error, and success states are required

## Video Processing

- Use FFmpeg/ffprobe subprocesses with timeout and exit-code checks
- Never build shell commands by unsafe string concatenation
- Store render timelines as JSON
- Validate outputs before marking a task successful

## Task Management

- Persist job state in SQLite
- Support retry count, error details, progress, and cancellation
- Use unique idempotency keys
- Do not run duplicate jobs for the same input and output type

## Security

- Bind local API to 127.0.0.1 by default
- Protect OBS WebSocket with authentication
- Keep secrets in OS credential storage
- Validate all paths against configured data roots
- Never log credentials

## Commit Messages

- Every commit subject and body must be written in Chinese.
- Conventional Commit type prefixes (`feat`, `fix`, `docs`, `chore`, `refactor`, `test`) may remain in English, but the description after the prefix must be Chinese.
- Examples: `feat: 新增完整对局重新渲染`, `fix: 修复全静音成片响度归一化失败`.
- English-only descriptions are not allowed; version numbers, file paths and command identifiers may remain unchanged.

## Repository Layout

```text
apps/desktop/          Vue 3 + TypeScript UI and Tauri 2 shell
services/local-api/    FastAPI API, SQLite models, capture agent
docs/                  Product, architecture, API, security and test docs
scripts/               Windows development and diagnostics scripts
data/                  Runtime data (git-ignored)
```

## Versioning

- Bump the minor version for every user-visible feature module (for example
  analysis, diagnostics, publishing) and the patch version for fixes.
- Keep these in sync: root `package.json`, `apps/desktop/package.json`,
  `apps/desktop/src-tauri/tauri.conf.json`, `apps/desktop/src-tauri/Cargo.toml`,
  `services/local-api/pyproject.toml`, `services/local-api/app/__init__.py`,
  `services/local-api/app/core/config.py`, and the UI footer version strings.
- Add a `CHANGELOG.md` section for the new version before committing.

## Commands

```powershell
# one-time setup
.\scripts\setup.ps1

# run API (http://127.0.0.1:8787) + Vite UI (http://127.0.0.1:1420)
.\scripts\dev-start.ps1
.\scripts\dev-stop.ps1

# verification
.\.venv\Scripts\python -m pytest services\local-api\tests -q
pnpm --dir apps\desktop test
pnpm --dir apps\desktop build
```

## Completion Report

For every task, report:
- Summary
- Files changed
- Database/API changes
- Tests run and results
- Manual verification steps
- Known limitations
- Next recommended task

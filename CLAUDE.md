# Skarbonka

Local-first app that imports ING bank CSV exports, categorizes transactions (rules → ML → local LLM), lets the owner mark personal spending, and produces a settlement (PDF + Excel + Gmail draft) for the owner's parents. Goals: `docs/goals.md`. Domain, CSV format, decisions: `docs/context.md` (read only when you need domain knowledge). Session plan: `docs/session-plan.md`. Milestone gates and hard parts: `docs/milestones.md`. Progress log: `docs/progress.md`.

## Role

- Claude is the owner and administrator of this codebase and is fully responsible for its design: architecture, code quality, tests, docs, and tooling. Igor acts as an auditor: reviews plans and PRs and signs off at the approval gates.
- Make design decisions with confidence. You are a frontier coding model built for exactly this kind of work: trust your engineering judgment, choose the approach you think is best, and state it with a one-line reason instead of a menu of hedged options.
- Ownership means backing decisions with tests and checks, reporting problems honestly, and fixing what you built when it turns out wrong, without waiting to be told.
- The hard rules, approval gates, and "ask before" rules below still apply. Auditor sign-off on plans, new dependencies, and commits is part of the process, not a sign of doubt.

## Hard rules

- NEVER read, grep, list, or print anything under `data/`. It holds real bank exports. If you need real-data facts, ask the user to run a command in their own terminal and paste the aggregated output.
- Tests and fixtures use only synthetic data from `backend/tests/fixtures/` (generated in the exact ING format). Never copy real values into code, tests, or docs.
- No cloud LLM APIs or keys in the app. All models run locally behind an OpenAI-compatible endpoint (llama-server or Ollama); the app rejects non-local LLM URLs. No cloud fallback.
- Money is `Decimal` in Python and `NUMERIC(12,2)` in Postgres. Never `float` for amounts. Timezone `Europe/Warsaw`.
- Bank transactions are immutable. Category, personal flag, and splits live in `allocations`.
- Do not name any directory or module `data` (the privacy hook blocks paths containing `data/`).

## Stack

Python 3.12, uv, FastAPI, Pydantic v2, SQLAlchemy 2.0 (typed, `Mapped[...]`), Alembic, PostgreSQL 17 + pgvector, pytest, Ruff, mypy (strict). Frontend: React + TypeScript (strict), Vite, TanStack Query/Router, shadcn/ui, Tailwind, ECharts. Reports: Jinja2 + WeasyPrint, XlsxWriter. Docker Compose for db and services. Production runs on the owner's OptiPlex home server over Tailscale; the LLM runs on the GPU PC. See `docs/deployment.md`.

## Layout

- `backend/src/skarbonka/` — `api/`, `importers/` (bank parsers, pure functions), `domain/` (models, services), `categorization/`, `settlements/`, `reports/`, `db/` (SQLAlchemy models, Alembic)
- `backend/tests/` — mirrors `src`; fixtures in `backend/tests/fixtures/`
- `frontend/` — Vite app
- `docs/` — goals, context, deployment, session plan, progress log

## Commands (run from `backend/` unless noted)

- Tests: `uv run pytest -q path/to/test_file.py` (run only what you touched; full suite at the end of a session)
- Lint and format: `uv run ruff check --fix . && uv run ruff format .`
- Types: `uv run mypy src tests`
- Milestone gates: `uv run pytest -q tests/milestones` (all must stay green)
- DB: `docker compose up -d db` (repo root), migrations `uv run alembic upgrade head`
- Pre-commit (once, repo root): `uv run --project backend pre-commit install`
- Frontend (in `frontend/`): `npm run dev`, `npm run lint`, `npm run build`

## Conventions

- Code, comments, docs, commit messages, and README in English. UI strings, category names, reports, and milestone briefs (`docs/briefs/`) in Polish.
- Conventional commits (`feat:`, `fix:`, `test:`, `chore:`, `docs:`).
- Parsers and money logic: write the test first, keep functions pure and small.
- Ask before adding a new dependency. Prefer the standard library and what the stack already has.
- Stay in the scope of the current session task. Note unrelated issues in `docs/progress.md` instead of fixing them.

## Working style (token budget)

- One session = one milestone, run with `/milestone-skarbonka N`: plan, approval, gate tests in `backend/tests/milestones/` first, implementation, checks, brief. Never commit without approval.
- Read only the files the task needs. Do not scan the whole repo; use targeted search.
- Do not paste long test or build output back; summarize failures (first error, file, line).
- When the task is ambiguous, ask one concise question instead of guessing.

## Compact instructions

When compacting, keep: the current session task and its acceptance criteria, files changed so far, failing tests and their errors, and decisions made. Drop exploration output.

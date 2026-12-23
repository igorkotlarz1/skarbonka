# Skarbonka

**Local-first AI for settling household expenses.** Import a bank CSV, let rules, ML and a local LLM sort the spending, untick what's personal, and send a clean settlement report. All of it runs on your own machine.

![status](https://img.shields.io/badge/status-early%20development-orange)
![python](https://img.shields.io/badge/python-3.12-blue)
![license](https://img.shields.io/badge/license-MIT-green)

## Why

I buy groceries for the household and get reimbursed by my parents. Until now that meant a Jupyter notebook, hand-cleaned bank exports, regex categories, and dropping personal purchases by row index. Skarbonka (Polish for *piggy bank*) turns it into a few clicks, without sending a single transaction to a cloud AI.

## Features

- [ ] **Smart CSV import (ING):** detects encoding and header, skips bank boilerplate, deduplicates, and checks totals against the bank's own summary
- [ ] **Layered categorization:** your rules → merchant memory → ML classifier → local LLM, each with a confidence score and a review queue
- [ ] **Personal vs shared:** one click to exclude a purchase, or split a receipt into parts
- [ ] **Settlements:** any period, PDF + Excel report, Gmail draft, automatic matching of the refund transfer
- [ ] **Dashboard:** category breakdown, trends, and next-month forecasts with uncertainty bands
- [ ] **AI assistant:** ask about your spending in Polish or English, backed by tools over MCP and read-only text-to-SQL

## Privacy by design

- Every model (LLM, embeddings, speech) runs locally behind an OpenAI-compatible API (llama.cpp or Ollama). The app refuses non-local model endpoints, and there is no cloud fallback.
- Self-hosted on a home server, reachable only over Tailscale. Nothing is exposed to the internet.
- Real bank exports never leave the machine and never enter the repo. Tests and the demo use synthetic data only.
- The only outbound traffic is the finished report you choose to email.

## Architecture

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'background': '#ffffff', 'primaryColor': '#eef2ff', 'primaryTextColor': '#111827', 'primaryBorderColor': '#6366f1', 'lineColor': '#9ca3af', 'edgeLabelBackground': '#ffffff'}}}%%
flowchart LR
    classDef node fill:#eef2ff,stroke:#6366f1,color:#111827
    CSV[Bank CSV] --> API[FastAPI]
    UI[React app] <--> API
    API <--> DB[(PostgreSQL + pgvector)]
    API --> Q[Redis + Celery]
    Q --> DB
    API <--> LLM[Local LLM on GPU PC]
    MCP[MCP server] <--> API
    API --> Mail[Gmail draft: PDF + Excel]
```

**Stack:** Python 3.12 · FastAPI · SQLAlchemy 2 · PostgreSQL + pgvector · React + TypeScript · shadcn/ui · ECharts · llama.cpp / Ollama · Tailscale · scikit-learn · MLflow · Docker Compose

## Run the app

Requirements: Docker (Engine or Desktop). From a clean clone:

```bash
git clone https://github.com/igorkotlarz1/skarbonka.git
cd skarbonka
docker compose up -d --build     # first build downloads about 2 GB (CPU torch for the classifier)
# open http://localhost:8000
```

The container migrates the database and, on a new one, loads the starting categories and rules.
It listens on localhost only: the app has no login.

1. Import an ING CSV export on the **Transakcje** page.
2. Categorize what is left on **Przegląd** and mark personal spending.
3. On **Rozliczenia** create the settlement, download the PDF and Excel, and send it.

Optional settings go in `.env` (see [`.env.example`](.env.example)). For Gmail drafts follow
[`docs/gmail.md`](docs/gmail.md), then start with the override that shares the token folder:

```bash
docker compose -f docker-compose.yml -f docker-compose.gmail.yml up -d
```

Commands run inside the container, for example `docker compose exec app skarbonka train`.

## Development

Requirements: Docker, [uv](https://docs.astral.sh/uv/) and Node.js LTS.

```bash
cp .env.example .env
docker compose up -d db
cd backend
uv sync                              # add --extra embeddings to train the classifier
uv run alembic upgrade head
uv run skarbonka seed
uv run pytest -q
uv run uvicorn skarbonka.api.main:app --reload   # http://localhost:8000/health
```

Frontend (in a second terminal, with the backend running):

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173, API calls are proxied to :8000
npm run api:types    # after an API change: regenerate src/api/schema.ts from the OpenAPI schema
```

## Roadmap

| Stage | Scope | Status |
| --- | --- | --- |
| MVP | ING import, rules + ML categorization, review, settlements, PDF/Excel, Gmail draft, basic dashboard | Built; [owner acceptance](docs/mvp-acceptance.md) open |
| 2 | Local LLM categorization, background jobs, retraining from corrections, MLflow, mBank import | Planned |
| 3 | Trends, anomalies, per-category forecasts with conformal intervals | Planned |
| 4 | AI assistant: MCP tools, text-to-SQL, approved actions, voice | Planned |
| 5 | Demo mode on synthetic data, parent accounts, remote access via Tailscale | Planned |

Design docs live in [`docs/`](docs/).

## License

[MIT](LICENSE)

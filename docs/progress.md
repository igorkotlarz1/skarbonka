# Progress log

Entries are appended by `/end-session`, newest at the bottom. `/start-session` reads only the last entry.

## 2026-10-29 S0: Setup
- Done: goals, context, requirements, session plan, Claude Code setup.
- Decisions: MVP covers ING only; mBank moves to stage 2.
- Next: S1, repository skeleton.

## 2026-11-20 M1: Repository skeleton
- Done: backend/ (uv, FastAPI /health, pydantic-settings, SQLAlchemy base with naming convention, Alembic wired to settings), docker-compose with pgvector/pg17 on 127.0.0.1, .env.example, pre-commit (bank-file block, ruff, mypy strict), GitHub Actions (lint, types, migrations, gates, tests, bank-file guard). Gate M1: 16 tests green.
- Decisions: test DB comes from SKARBONKA_TEST_DATABASE_URL (defaults to compose); a down DB fails the gate, never skips. Alembic reads the URL from settings or `-x url=`.
- Hard parts: privacy hook scans file contents, so tests build the raw-folder path at runtime; hatchling rejects readme outside backend/; Starlette warns that httpx is deprecated for httpx2 (not switched, needs approval).
- Next: M2, synthetic ING generator.

## 2026-11-20 M2: Synthetic ING generator
- Done: `importers/synthetic_ing.py` (reproducible generator: metadata, 21-field header, 22-field rows, footer, cp1250 or UTF-8 with BOM, card/BLIK/transfers/refund/internal transfer, seasonality, invented Katowice and Gliwice merchants), CLI to regenerate fixtures, 4 fixtures in `tests/fixtures/ing/`. Gate M2: 12 tests green (28 with M1).
- Decisions: amounts built from integer grosze (no float anywhere); fixtures checked byte-for-byte against regeneration; `.gitattributes` keeps fixtures out of line-ending conversion.
- Hard parts: metadata layout, non-card operation codes and row order are assumptions; holds (`Kwota blokady`) not generated yet. Owner to compare structure with a real export.
- Next: M3, ING parser and `inspect`.

## 2026-11-20 M3: ING parser and inspect
- Done: `importers/ing.py` (pure: strict encoding detection without latin-1, separator detection, header found by name, positional `Waluta` binding, metadata regexes tolerant to two layouts, field cleaning, quarantine with value-free reasons, count and debit/credit validation as warnings), `skarbonka inspect` CLI printing only aggregates. Gate M3: 18 tests (46 with M1–M2).
- Decisions: row validity is "last filled cell is Konto", not a field count; unknown operation codes pass through as kind `unknown`; hold-only rows use the hold amount.
- Hard parts: 22 vs 21 fields may be an anonymization artefact; ASCII-only files report utf-8; hold handling unconfirmed.
- Next: owner runs `inspect` on 2–3 real exports; then M4 (schema and import, Opus).

## 2026-11-21 M4: Schema and import
- Done: SQLAlchemy models and the first Alembic migration (accounts, import_batches, raw_rows, transactions, allocations, categories, merchants, merchant_aliases, rules, settlements, audit_log; money NUMERIC(12,2) with an explicit currency, original amount and currency kept; pgvector extension enabled), `domain/imports.py` (parse → skip holds → dedup → one allocation per transaction → batch stats), `POST /imports` (several files, per-file stats, a broken file fails alone) and `GET /imports`. Gate M4: 12 tests (58 with M1–M3) + 4 unit tests.
- Decisions: hold-only rows are not imported, only counted (`holds_skipped`), so a hold that later becomes a booking can never be counted twice. Dedup key is unique in the DB: `nr:<account>:<number>` or `fp:<sha256>` with an occurrence index for rows without a number. Statuses are strings with CHECK constraints, not Postgres enums (cheaper migrations). Tests get their own `skarbonka_test` DB and roll back every test. New dependency: python-multipart (approved).
- Hard parts: the occurrence index keeps identical unnumbered purchases apart, but only if both exports contain the whole day; a file cut mid-day could still mismatch. Real exports seem to always carry a number, so this is theoretical until `inspect` shows otherwise.
- Next: owner runs `inspect` on real exports; then M3.5 (Revolut, NBP) or M5 (merchants and rules).

## 2026-11-21 M5: Merchants and rules
- Done: `categorization/merchants.py` (counterparty split on 2+ spaces, processor prefix and trailing country stripped, merchant key without digit tokens, whole-word keyword match), `categorization/rules.py` (Pydantic conditions with unknown keys rejected, pure priority evaluation per outcome field), `categorization/categories.toml` + `skarbonka seed` (editable category tree, merchants with keywords, rules), `domain/categorize.py` (alias → keyword → new merchant, rules → merchant memory, own-account transfer pairs ±2 days into the excluded "Przelewy własne"), API `GET/POST /rules`, `POST /rules/preview`, `POST /categorize`, `PUT /transactions/{id}/category` (manual label, optional "remember for merchant", audit log). Import categorizes new rows. Gate M5: 11 tests (69 with M1–M4) + 10 unit tests.
- Decisions: the tree, merchants and rules live in a TOML file the owner edits; `seed` is idempotent (TOML wins for rules, merchant default category is set only when empty so manual teaching survives). Manual and split allocations are never touched by automatic layers. `transactions.merchant_id` is derived enrichment, not bank data. `allocations.suggested_category_id` added now for the M8 "LLM suggests, owner accepts or corrects" flow.
- Hard parts: the gate checks the starting rules from `docs/context.md`; the owner's notebook rules are not compared yet. Internal transfer detection is greedy (first equal inflow wins), fine for two accounts.
- Next: owner runs `seed`; notebook rules comparison; M3.5 (Revolut) once an anonymized CSV exists, else M6.

## 2026-11-22 M6: ML classifier
- Done: `categorization/features.py` (text without digits and card noise + log amount, income flag, weekday, kind, account), `classifier.py` (logistic regression, temperature-scaled calibration, joblib save/load), `evaluate.py` (merchant-grouped split, macro-F1, per-class, coverage and accuracy at threshold, expected calibration error), `synthetic_labels.py` (invented labelled merchants), `domain/training.py` (labels from manual, rule and merchant allocations), ML layer in `categorize()` (above threshold → `ml` with confidence, below → no category + `suggested_category_id`), `GET /review-queue`, CLI `skarbonka train` / `skarbonka evaluate`. Gate M6: 8 tests (78 with M1–M5) + 5 unit tests.
- Decisions: the model predicts the category only; the personal flag stays with rules and the owner. Two text backends: TF-IDF char n-grams (default) and multilingual-e5-small (optional `embeddings` extra, torch from the CPU index). New dependencies: scikit-learn; optional sentence-transformers + torch (approved). Threshold 0.8 to start, tuned on the gold set. The gold set is labelled in the UI (M7/M8), not as a CSV.
- Hard parts: sigmoid calibration made the model underconfident (ECE 0.30, 30% coverage at 0.8 with 98% accuracy); temperature scaling fixed it (ECE 0.11, 78% coverage). On synthetic data TF-IDF beats e5 because invented shop-type stems repeat across merchants; real data decides. Training labels are mostly silver (rules, merchant memory) until the owner confirms ~300 by hand.
- Next: M7 (frontend skeleton and transaction list); owner runs `skarbonka evaluate --backends tfidf e5` on real data once labels exist.

## 2026-11-22 M7: Frontend skeleton and transaction list
- Done: backend `GET /categories`, `GET /transactions` (period, category with children, merchant, personal, needs-review, text; newest first; pages up to 500), `PATCH /allocations/{id}` and `POST /allocations/bulk` (all or nothing), both through `domain/allocations.owner_change` (source `manual` + audit row). `skarbonka.api.openapi` prints the schema; `frontend/openapi.json` is a snapshot checked by a test. Frontend in `frontend/`: Vite 8, React 19, TypeScript strict, Tailwind v4, shadcn/ui (radix, nova), TanStack Query and Router, types generated by openapi-typescript, transaction list with filters in the URL, inline category select, accept-the-suggestion button, personal switch, multi-select bulk bar, pagination, light/dark mode, Polish UI. CI runs `npm ci`, lint and build. Gate M7: 6 tests (84 with M1–M6) + 1 snapshot test; checked end to end in headless Chromium on synthetic data.
- Decisions: amounts stay strings in the browser and are formatted by string, never parsed to numbers. Filters live in the URL so a view can be bookmarked. A transaction with several allocations shows and edits its first part; the split editor comes in M8. New dev dependency: openapi-typescript (approved); TypeScript pinned to 5.9 for it.
- Hard parts: shadcn's CLI fetches from `ui.shadcn.com` (added to the network allowlist). No frontend unit tests yet (vitest would be a new dependency).
- Next: owner labels a gold set in the list; M8 (review queue screen and splits).

## 2026-11-22 M8: Review queue and splits
- Done: `domain/splits.py` (pure `check_split`: whole grosze, no zero parts, one sign, exact sum; `split_transaction` replaces allocations with `manual` parts and audits before/after), `domain/suggestions.py` ("merchant → category" rule proposal with its current reach), API `PUT /transactions/{id}/splits`, `POST /allocations/{id}/accept` (optionally remembers the merchant), `rule_suggestion` in the `PATCH /allocations/{id}` response, an `atomic()` block that commits change and audit together or rolls both back. Frontend: `/przeglad` review screen driven by the keyboard (Enter accept, `/` category search, O personal, P split, Z remember, R make rule, ←/→), split dialog with a live "left to allocate" counter, split button in the list. Gate M8: 9 tests (93 with M1–M7) + 10 unit tests.
- Decisions: a transaction already in a settlement cannot be split (409); corrections belong to M9. A one-part split merges a split back. Rule proposals only for single-allocation transactions with a known merchant. The review screen edits the first uncategorized part of a split.
- Hard parts: the test session joins an outer transaction, so a request's rollback also undid uncommitted fixture data; the M8 fixture now commits after loading, like a real import. Keyboard shortcuts stay off in inputs, dialogs and on focused buttons (Enter there already clicks).
- Next: M9 (settlements); owner reviews the real queue and labels the gold set.


## 2026-12-02 M9: Settlements
- Done: `domain/settlements.py` (live lines for a period: ING only, not personal, not excluded, not claimed; debits plus card/BLIK credits as shop refunds; transaction-date periods; late rows from already sent periods; per-category totals beside the previous settlement; send/reopen/delete; refund candidates, exact auto-match, near-amount suggestion, manual linking of several transfers or "paid anyway"), migration (`paid` status, `paid_at`, `settlement_payments`, at most one draft), API `/settlements` (list, preview, create, get, send, reopen, delete, refund-candidates, payments, match-refunds), 409 on every allocation edit once sent, automatic layers skip locked allocations, refund matching after each import. Frontend `/rozliczenia` (list, new with live preview, detail with send/reopen/delete and refund linking). Gate M9: 11 tests (104 with M1–M8) + 6 unit tests; checked in headless Chromium on synthetic data.
- Decisions: a draft owns no allocations and is recomputed on every read; sending claims them, freezes the total and locks them, so "locked" is simply `settlement_id IS NOT NULL`. A draft cannot be sent while a line has no category. Near amount = within ±10% of the total. First settlement defaults to the 1st of the current month. "Sent" only marks the status; the email comes in M11.
- Hard parts: the M8 gate puts a draft's id on an allocation and expects a split to fail, which ruled out drafts that claim allocations; outgoing transfers (e.g. rent) count unless personal; a positive BLIK from the parents would look like a shop refund; the Vite proxy needed `/settlements`.
- Next: owner decides on outgoing transfers and runs a first real settlement; M10 (PDF and Excel).

## 2026-12-18 M10: PDF and Excel report
- Done: `reports/model.py` (report from the settlement summary: amounts to refund with the sign flipped, category paths, previous totals, `rozliczenie_d.m-d.m.yyyy` filename, Polish money format), `reports/charts.py` (pie and horizontal bars as inline SVG, previous period as a grey bar), `reports/templates/settlement.html` + `reports/pdf.py` (Jinja2 + WeasyPrint, A4, DejaVu Sans, page 1 total/comparison/charts, page 2+ the list, "Strona X z Y" footer), `reports/excel.py` (XlsxWriter, notebook layout Data/Sklep/Kategoria/Kwota, per-category sums, SUMA, currency format, values only, native pie and bar charts), API `GET /settlements/{id}/report.pdf|xlsx`, PDF/Excel buttons on the settlement page. Gate M10: 4 tests (108 with M1–M9); downloads checked in headless Chromium.
- Decisions: charts are hand-made SVG, not matplotlib (no extra dependency, crisp in the PDF). Excel amounts are numbers, not formulas, so the file opens the same in any viewer. A sent settlement's report uses its frozen allocations; a draft's report says "szkic". New dependencies: jinja2, weasyprint, xlsxwriter; dev pypdf, openpyxl (approved).
- Hard parts: WeasyPrint needs Pango and HarfBuzz from the OS (CI installs them); the footer fell back to a serif font until the font was set in the page margin boxes; the category table overflowed until it was allowed to shrink. Generated reports must never be committed (bank-files-guard).
- Next: owner opens a real PDF on the phone; M11 (Gmail draft).

## 2026-12-19 M11: Gmail draft
- Done: `reports/mail.py` (subject and body from a Jinja text template whose first line is `Temat:`, Polish plural for the line count, MIME message with the PDF and Excel), `reports/gmail.py` (REST client with only `create_draft`, `gmail.compose` scope, token saved 0600 in `~/.config/skarbonka`, refresh on load, one-time `authorize` via the installed-app flow), settings `email_to`, `email_template`, `gmail_dir` (rejected inside the repo), migration `gmail_draft_id` + `drafted_at`, API `POST /settlements/{id}/gmail-draft` (sent or paid only), CLI `skarbonka gmail-auth`, "Szkic w Gmailu" button with a link to Gmail drafts, `docs/gmail.md`. Gate M11: 4 tests (112 with M1–M10).
- Decisions: recipients and template live in `.env` (no settings screen yet). A draft is offered only for a sent settlement, so the attachments match the frozen total. The message is built with the standard library and posted to the Gmail REST API through google-auth's session instead of the large discovery client. New dependency: google-auth-oauthlib (approved).
- Hard parts: in "Testing" mode refresh tokens expire after 7 days; `docs/gmail.md` explains publishing the personal app to "In production" without verification. The real OAuth sign-in cannot run in CI or in the cloud container; only the owner can check the draft end to end.
- Next: owner sets up Google Cloud per `docs/gmail.md` and checks a real draft; M12 (dashboard).

## 2026-12-21 M11 hardening: Gmail error paths and token write
- Done: a Gmail failure is now a clean API answer instead of a 500: 401 or a refresh Google refuses gives 409 naming `gmail-auth`, any other Gmail status or a dropped connection gives 502 with our own text (Google's answer can echo the token, so it is never passed on); the token file is replaced atomically through a 0600 temp file in the same folder; docs and comments no longer say the token can only create drafts. Gate `test_m11_gmail_errors.py`: 5 tests (117 gates in all, 153 in the suite).
- Decisions: a second, parallel M11 (own client, own OAuth flow, own token format) was written in another session while this one ran; `main`'s version (google-auth-oauthlib, draft id stored on the settlement) stays the base and that PR is closed as superseded. Only the missing hardening was ported.
- Hard parts: `gmail.compose` also allows sending mail, so only our code keeps it to `drafts.create` and the token file is as sensitive as a password; google-auth raises `RefreshError`, not a `requests` error, when Google refuses its automatic refresh.
- Next: owner runs the first real `gmail-auth`; M12 (dashboard).

## 2026-12-23 M12: dashboard
- Done: `GET /dashboard` (`domain/dashboard.py`, sums grouped by top-level category in SQL) and the "Pulpit" page, now the start page: two views (settlements without personal spending, my spending with it), month stepper and custom range, four tiles (total, change, needs review, awaiting refund), donut and current-vs-previous bars, click through to the transaction list, light and dark, phone width. Gate M12: 4 tests (121 gates, 157 in the suite).
- Decisions: "previous period" is the equal number of days just before the range, so a 31-day month compares with 31 days, not with the calendar month before. A category keeps its colour whatever its rank. ECharts 6 (approved) with a small wrapper of our own instead of a React binding.
- Hard parts: a fifth nav link pushed the header past a phone screen, so the nav now wraps below `sm`; the single JS bundle is about 1 MB (345 kB gzipped), fine for a tailnet app, split it if it ever matters.
- Next: M13 (MVP acceptance).

## 2026-12-23 M13: MVP acceptance
- Done: regression test of the settlement total against the notebook's rules (2834.74 on `plain.csv`), `docs/mvp-acceptance.md` mapping every MVP metric to a test or an owner check, coverage of importers and settlements enforced in CI (at least 90% each), `Dockerfile` + `app` service so `docker compose up` runs the whole app, a CI `compose` smoke job, README setup. Gate M13: 4 tests (125 gates, 161 in the suite). New dev dependency: pytest-cov (approved with the plan).
- Not done (owner): compare with a real `tracker.ipynb` run, label about 300 transactions and run `evaluate`, time a review, create a real Gmail draft, first real settlement.
- Decisions: the API serves the built frontend (one image, Ubuntu 24.04, CPU embeddings); the port is bound to localhost because there is no login; a container start seeds only a database without rules; the Gmail token folder is mounted by an opt-in override file.
- Next: owner checks; M14 (OptiPlex + Tailscale).

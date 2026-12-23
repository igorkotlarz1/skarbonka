# MVP acceptance (M13)

Each success metric from `docs/goals.md`, and what shows it. Gate tests live in
`backend/tests/milestones/`. "Owner:" marks a check that needs real data or the owner's machine.

| Metric | Evidence | Status |
| --- | --- | --- |
| An ING file imports without manual fixes; row count and total match the bank's summary. | `test_m03_ing_parser.py::test_clean_fixtures_match_their_metadata`, `test_m04_schema_import.py::test_import_creates_one_allocation_per_transaction` | Passes on synthetic files. Owner: import a real export and read the import report. |
| Re-importing the same period adds 0 duplicates. | `test_m04_schema_import.py::test_reimport_adds_nothing` | Passes. |
| The classifier beats the notebook's regexes on an owner-reviewed test set. | Owner: label about 300 transactions in the UI, then run `uv run skarbonka evaluate`. | **Open:** no test set yet. |
| Reviewing a week or month takes under 5 minutes. | Owner: time the review of one real month. | **Open.** |
| The settlement total matches a manual calculation to the grosz. | `test_m09_settlements.py::test_total_matches_hand_calculation`, `test_m13_mvp.py::test_settlement_total_matches_the_notebook_rules` | Passes. Owner: run `tracker.ipynb` on `backend/tests/fixtures/ing/plain.csv` and compare with 2834.74. **Open.** |
| PDF and Excel land as a Gmail draft. | `test_m11_gmail_draft.py::test_creates_draft_never_sends` | Passes against a fake Gmail. Owner: set up Google Cloud (`docs/gmail.md`) and create a real draft. **Open.** |
| Everything starts with `docker compose up`. | `test_m13_mvp.py::test_app_serves_the_built_frontend_beside_the_api`, and the `compose` job in CI | Passes in CI from a clean clone. |

MVP is accepted when the owner sends the first real settlement without the notebook.

"""M13 gate: MVP acceptance.

Coverage (importers and settlements at least 90%) and the `docker compose up` smoke test
cannot run inside pytest; CI enforces both (`.github/workflows/ci.yml`).
"""

import csv
import io
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from skarbonka.api.main import create_app
from skarbonka.categorization.seed import load_seed, seed
from skarbonka.db.models import Allocation
from skarbonka.domain.categories import category_by_path
from skarbonka.domain.imports import import_ing_file
from skarbonka.domain.settlements import summarize

REPO = Path(__file__).resolve().parents[3]
FIXTURE = REPO / "backend" / "tests" / "fixtures" / "ing" / "plain.csv"


def notebook_total(content: bytes) -> Decimal:
    """What `tracker.ipynb` did with a file: every payment except the personal ones, less
    shop refunds. Independent of the app: plain `csv` over the raw lines."""
    lines = content.decode("cp1250").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("Data transakcji;"))
    total = Decimal(0)
    for row in csv.reader(io.StringIO("\n".join(lines[start + 1 :])), delimiter=";"):
        if len(row) < 9 or not row[8]:
            continue
        who, title, amount = row[2], row[3], Decimal(row[8].replace(",", "."))
        refund = amount > 0 and "Zwrot płatności kartą" in title
        personal = re.search("ŻABKA|ZABKA|GYM|BOOKING", who.upper())
        if (amount < 0 or refund) and not personal:
            total -= amount
    return total


def test_settlement_total_matches_the_notebook_rules(db: Session) -> None:
    """Regression: the settlement total equals the notebook's total for the same file."""
    seed(db, load_seed())
    content = FIXTURE.read_bytes()
    import_ing_file(db, FIXTURE.name, content, model=None)
    total = summarize(db, date(2026, 1, 5), date(2026, 2, 4)).total
    # 18 debits 2893.62 - Żabka 48.82 - shop refund 10.06. The owner's own notebook run on
    # this file is still to be compared with this number (docs/mvp-acceptance.md).
    assert total == notebook_total(content) == Decimal("2834.74")


def test_every_mvp_metric_has_evidence() -> None:
    """Every success metric in goals.md names a gate test or an owner check."""
    goals = (REPO / "docs" / "goals.md").read_text(encoding="utf-8")
    section = goals.split("## MVP success metrics")[1].split("\n## ")[0]
    metrics = [line[2:].strip() for line in section.splitlines() if line.startswith("- ")]
    table = (REPO / "docs" / "mvp-acceptance.md").read_text(encoding="utf-8")
    split = (
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in table.splitlines()
        if line.startswith("| ")
    )
    rows = {cells[0]: cells[1] for cells in split if len(cells) > 1}
    assert metrics
    for metric in metrics:
        evidence = rows.get(metric, "")
        tests = re.findall(r"`(test_\w+\.py)::(test_\w+)`", evidence)
        assert tests or "Owner:" in evidence, f"no evidence for: {metric}"
        for file, name in tests:
            source = (REPO / "backend" / "tests" / "milestones" / file).read_text("utf-8")
            assert f"def {name}(" in source, f"{file}::{name} does not exist"


def test_app_serves_the_built_frontend_beside_the_api(tmp_path: Path) -> None:
    """One container serves both: app routes get the page, API paths stay the API."""
    (tmp_path / "index.html").write_text("<title>Skarbonka</title>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path.parent / "secret.txt").write_text("secret")
    page = {"accept": "text/html"}
    with TestClient(create_app(static_dir=tmp_path)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert "Skarbonka" in client.get("/pulpit", headers=page).text
        assert client.get("/assets/app.js").text == "console.log(1)"
        assert client.get("/no-such-api").status_code == 404
        assert "secret" not in client.get("/%2E%2E/secret.txt").text
        assert client.get("/%00").status_code == 404


def test_reopened_settlement_releases_its_lines(db: Session, client: TestClient) -> None:
    """Coverage of settlements: reopening a sent settlement unlocks what it had claimed."""
    seed(db, load_seed())
    import_ing_file(db, FIXTURE.name, FIXTURE.read_bytes(), model=None)
    for allocation in db.scalars(select(Allocation).where(Allocation.category_id.is_(None))):
        allocation.category_id = category_by_path(db, "Inne").id
    db.commit()
    period = {"period_start": "2026-01-05", "period_end": "2026-02-04"}
    response = client.post("/settlements", json=period)
    assert response.status_code == 201, response.text
    created = response.json()
    assert client.post(f"/settlements/{created['id']}/send").status_code == 200
    claimed = select(Allocation).where(Allocation.settlement_id == created["id"])
    assert db.scalars(claimed).all()

    assert client.post(f"/settlements/{created['id']}/reopen").status_code == 200
    assert not db.scalars(claimed).all()
    assert client.get(f"/settlements/{created['id']}").json()["status"] == "draft"

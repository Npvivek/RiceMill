from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.v2.ai.service import AnalysisFailure, AnalysisService, PostgresAnalysisRepository
from app.v2.ai.tools import MAX_ROWS, AnalysisInputError, AnalysisTools, DatasetSnapshot
from tests.test_analysis_tools import IMPORT, USER, VERSION, row


class FakeRepository:
    def __init__(self):
        self.rows = (row(1, "income", "10.00"), row(2, "expense", "2.00"))
        self.saved = None
        self.attempts = 0
        self.fail_once = True
        self.finished = None
        self.errors = []
        self.cancelled = False

    def load(self, user_id, version_id):
        assert user_id == USER and version_id == VERSION
        return DatasetSnapshot(VERSION, IMPORT, self.rows, 0, 0)

    def claim(self, user_id, run_id):
        assert user_id == USER
        self.attempts += 1
        return self.attempts

    def latest_state(self, user_id, run_id):
        return self.saved

    def get(self, user_id, run_id):
        assert user_id == USER
        return {"dataset_version_id": VERSION}

    def checkpoint(self, user_id, run_id, attempt, state):
        if self.cancelled:
            raise AnalysisFailure("run_inactive", "Cancelled")
        self.saved = dict(state)
        if state["stage"] == "compute_metrics" and self.fail_once:
            self.fail_once = False
            raise RuntimeError("synthetic process interruption")

    def finish(self, user_id, run_id, attempt, findings):
        self.finished = findings

    def fail(self, user_id, run_id, attempt, code, message):
        self.errors.append(code)


def test_retry_resumes_checkpoint_and_commits_one_report():
    repo = FakeRepository()
    service = AnalysisService(repo)
    from uuid import uuid4
    run_id = uuid4()
    service.execute(USER, run_id)
    assert repo.errors == ["analysis_unavailable"]
    assert repo.saved["stage"] == "compute_metrics"
    service.execute(USER, run_id)
    assert repo.attempts == 2
    assert repo.finished is not None
    assert repo.finished[0]["title"] == "Recorded cash flow"
    assert len(repo.saved["tool_calls"]) == 4


def test_cancelled_run_cannot_persist_next_stage():
    repo = FakeRepository()
    repo.cancelled = True
    service = AnalysisService(repo)
    from uuid import uuid4
    service.execute(USER, uuid4())
    assert repo.finished is None
    assert repo.errors == []


class _FakeMappings:
    def __init__(self, rows):
        self._rows = list(rows)

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None

    def one(self):
        assert len(self._rows) == 1
        return self._rows[0]

    def __iter__(self):
        return iter(self._rows)


class _FakeResult:
    def __init__(self, rows=None, scalar=None):
        self._rows = list(rows or [])
        self._scalar = scalar

    def mappings(self):
        return _FakeMappings(self._rows)

    def scalar_one_or_none(self):
        return self._scalar


class _FakeSession:
    def __init__(self, handler):
        self._handler = handler
        self.calls = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append((sql, dict(params or {})))
        return self._handler(sql, dict(params or {}))


def _repo_with_session(session):
    repo = PostgresAnalysisRepository.__new__(PostgresAnalysisRepository)
    repo.engine = None  # type: ignore[assignment]

    @contextmanager
    def _session(_user_id):
        yield session

    repo._session = _session  # type: ignore[method-assign]
    repo._workspace = lambda _s, _u: type("WS", (), {"id": uuid4()})()  # type: ignore[method-assign]
    return repo


def _ledger_db_rows(count: int):
    return [
        {
            "id": uuid4(),
            "source_row_id": uuid4(),
            "transaction_date": date(2026, 9, (idx % 28) + 1),
            "description": f"entry {idx}",
            "direction": "income" if idx % 2 == 0 else "expense",
            "amount": Decimal("10.00"),
            "category": "Sales",
            "sheet_name": "Ledger",
            "row_number": idx + 2,
        }
        for idx in range(count)
    ]


@pytest.mark.parametrize("row_count", [10_005, 25_001])
def test_postgres_repository_load_respects_max_rows_limit(row_count: int):
    db_rows = _ledger_db_rows(row_count)

    def handler(sql: str, params: dict):
        if "from public.dataset_versions v" in sql:
            return _FakeResult([{"id": VERSION, "import_id": IMPORT}])
        if "from public.transactions t" in sql:
            assert params["max_rows"] == MAX_ROWS + 1
            return _FakeResult(db_rows[: params["max_rows"]])
        if "from public.source_rows" in sql:
            return _FakeResult([{"excluded": 2, "review": 0}])
        raise AssertionError(f"Unexpected SQL: {sql}")

    session = _FakeSession(handler)
    repo = _repo_with_session(session)
    snapshot = repo.load(USER, VERSION)
    assert len(snapshot.rows) == row_count
    assert snapshot.excluded_count == 2
    assert any("limit :max_rows" in sql.lower() for sql, _ in session.calls)

    tools = AnalysisTools(repo, USER)
    if row_count <= MAX_ROWS:
        quality = tools.get_data_quality(VERSION)
        assert quality["transaction_count"] == row_count
    else:
        with pytest.raises(AnalysisInputError, match="25,000"):
            tools.get_data_quality(VERSION)


def test_postgres_repository_get_enriches_inline_evidence():
    run_id = uuid4()
    workspace_id = uuid4()
    tx_id = uuid4()
    now = datetime.now(timezone.utc)

    def handler(sql: str, params: dict):
        if "from public.analysis_runs" in sql:
            return _FakeResult([{
                "id": run_id,
                "dataset_version_id": VERSION,
                "status": "completed",
                "attempt_count": 1,
                "active_lease_until": None,
                "error_code": None,
                "error_message": None,
                "started_at": now,
                "completed_at": now,
                "created_at": now,
            }])
        if "from public.findings" in sql:
            return _FakeResult([{
                "id": uuid4(),
                "type": "outlier",
                "severity": "medium",
                "title": "Large entry",
                "explanation": "Review large entry.",
                "metric_refs": ["median"],
                "source_refs": [str(tx_id), "not-a-uuid"],
                "limitations": "Relative only.",
                "suggested_check": "Check voucher.",
            }])
        if "from public.transactions t" in sql:
            assert params["ids"] == [str(tx_id)]
            return _FakeResult([{
                "id": tx_id,
                "transaction_date": date(2026, 9, 12),
                "description": "Rice bran bulk sale",
                "direction": "income",
                "amount": Decimal("1250.5"),
                "category": "Rice bran",
                "sheet_name": "Revenue",
                "row_number": 14,
                "raw_cells": {"Amount": "1250.50"},
            }])
        if "from public.tool_results" in sql:
            return _FakeResult([])
        if "from public.graph_checkpoints" in sql:
            return _FakeResult(scalar="validate_findings")
        raise AssertionError(f"Unexpected SQL: {sql}")

    session = _FakeSession(handler)
    repo = _repo_with_session(session)
    run = repo.get(USER, run_id) if False else repo._get(session, workspace_id, run_id)
    assert run["stage"] == "validate_findings"
    evidence = run["findings"][0]["evidence"]
    assert len(evidence) == 1
    assert evidence[0]["id"] == tx_id
    assert evidence[0]["amount"] == "1250.50"
    assert evidence[0]["source_sheet"] == "Revenue"
    assert evidence[0]["source_row"] == 14
    assert evidence[0]["value_source"] == "literal"
    assert evidence[0]["cash_flow_scope"] == "operating"

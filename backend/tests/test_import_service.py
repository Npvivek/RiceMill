"""Service behavior uses in-memory adapters; SQL commit rollback uses a fake session."""

import hashlib
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import OperationalError

import app.v2.imports.repository as service_module
from app.v2.imports.models import ImportFailure, ImportResult
from app.v2.imports.service import ImportService, PostgresImportRepository
from tests.test_import_parser import workbook_bytes

USER = UUID("a84e07a2-c26b-4830-95a0-eb92fd56f02d")
WORKSPACE = UUID("54891ac8-d297-43c4-b654-b984cf81c92b")


def result(import_id: UUID, status: str = "staged") -> ImportResult:
    return ImportResult(import_id, "book.xlsx", status, 0, 0, Decimal("0"), Decimal("0"), datetime.now(UTC))  # type: ignore[arg-type]


class MemoryRepository:
    def __init__(self) -> None:
        self.records: dict[str, ImportResult] = {}
        self.uploaders: dict[str, UUID] = {}
        self.failed: list[tuple[UUID, str]] = []
        self.commit_calls = 0
        self.version_calls = 0
        self.paths: dict[UUID, str] = {}

    def reserve(self, user: UUID, _name: str, file_hash: str, _size: int, upload) -> tuple[ImportResult, bool]:
        if file_hash in self.records:
            existing = self.records[file_hash]
            if existing.status == "failed" and self.uploaders[file_hash] == user:
                retried = replace(existing, status="staged", error_code=None, error_message=None)
                self.records[file_hash] = retried
                return retried, False
            return existing, True
        new = result(uuid4())
        path = f"{WORKSPACE}/{new.id}.xlsx"
        upload(path)
        self.records[file_hash] = new
        self.uploaders[file_hash] = user
        self.paths[new.id] = path
        return new, False

    def mark_failed(self, _user: UUID, import_id: UUID, code: str, message: str) -> None:
        self.failed.append((import_id, code))
        for key, value in self.records.items():
            if value.id == import_id:
                self.records[key] = replace(value, status="failed", error_code=code, error_message=message)
                break

    def commit(self, _user: UUID, import_id: UUID, workbook) -> ImportResult:
        self.commit_calls += 1
        committed = ImportResult(import_id, "book.xlsx", "committed", len(workbook.rows), len(workbook.rows),
                                 workbook.income_total, workbook.expense_total, datetime.now(UTC))
        for key, value in self.records.items():
            if value.id == import_id:
                self.records[key] = committed
                break
        return committed

    def reparse_target(self, user: UUID, import_id: UUID) -> str:
        for file_hash, rec in self.records.items():
            if rec.id == import_id:
                if self.uploaders[file_hash] != user:
                    raise ImportFailure("reparse_denied", "Only uploader", 403)
                return self.paths[import_id]
        raise ImportFailure("import_not_found", "Not found", 404)

    def append_version(self, _user: UUID, import_id: UUID, workbook) -> ImportResult:
        self.version_calls += 1
        updated = ImportResult(import_id, "book.xlsx", "committed", len(workbook.rows), len(workbook.rows),
                               workbook.income_total, workbook.expense_total, datetime.now(UTC))
        for key, value in self.records.items():
            if value.id == import_id:
                self.records[key] = updated
                break
        return updated


class MemoryStorage:
    def __init__(self, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail
        self.blobs: dict[str, bytes] = {}

    def upload(self, path: str, content: bytes, _token: str) -> None:
        self.calls += 1
        if self.fail:
            raise ImportFailure("storage_unavailable", "Storage unavailable.", 503, True)
        self.blobs[path] = content

    def download(self, path: str, _token: str) -> bytes:
        if self.fail:
            raise ImportFailure("storage_unavailable", "Storage unavailable.", 503, True)
        return self.blobs[path]


def valid_bytes() -> bytes:
    return workbook_bytes("Income", [["Date", "Description", "Amount"],
                                     ["01/09/2026", "Rice sale", "12.50"]])


def test_same_hash_returns_existing_without_second_upload_or_commit() -> None:
    repository, storage = MemoryRepository(), MemoryStorage()
    service = ImportService(repository, storage)
    content = valid_bytes()
    first, duplicate_first = service.create_import(USER, "token", "book.xlsx", content)
    second, duplicate_second = service.create_import(USER, "token", "book.xlsx", content)
    assert (duplicate_first, duplicate_second) == (False, True)
    assert first.id == second.id
    assert len(repository.records) == storage.calls == repository.commit_calls == 1


def test_storage_failure_rolls_back_reservation_and_allows_retry() -> None:
    repository, storage = MemoryRepository(), MemoryStorage(fail=True)
    service = ImportService(repository, storage)
    with pytest.raises(ImportFailure) as error:
        service.create_import(USER, "token", "book.xlsx", valid_bytes())
    assert error.value.code == "storage_unavailable"
    assert repository.records == {}
    storage.fail = False
    imported, duplicate = service.create_import(USER, "token", "book.xlsx", valid_bytes())
    assert imported.status == "committed" and not duplicate


def test_import_commits_valid_rows_when_other_rows_are_excluded() -> None:
    repository = MemoryRepository()
    service = ImportService(repository, MemoryStorage())
    workbook = workbook_bytes("Income", [
        ["Date", "Description", "Amount"],
        ["31/02/2026", "Bad date", "10.00"],
        ["01/09/2026", "Rice sale", "12.50"],
        ["02/09/2026", "Transport advance", None],
    ])
    imported, duplicate = service.create_import(USER, "token", "book.xlsx", workbook)
    assert imported.status == "committed" and not duplicate
    assert imported.transaction_count == 1
    assert imported.income_total == Decimal("12.50")
    assert repository.failed == []
    assert repository.commit_calls == 1


def test_no_valid_transactions_marks_import_failed_without_ledger_commit() -> None:
    repository = MemoryRepository()
    service = ImportService(repository, MemoryStorage())
    invalid = workbook_bytes("Income", [["Date", "Description", "Amount"],
                                        ["31/02/2026", "Rice sale", "10.00"]])
    with pytest.raises(ImportFailure) as error:
        service.create_import(USER, "token", "book.xlsx", invalid)
    assert error.value.status_code == 422
    assert error.value.import_id == repository.failed[0][0]
    assert repository.failed[0][1] == "no_transactions"
    assert repository.commit_calls == 0


def test_same_hash_failed_import_retries_without_another_row_or_upload() -> None:
    repository, storage = MemoryRepository(), MemoryStorage()
    content = valid_bytes()
    staged, duplicate = repository.reserve(
        USER, "book.xlsx", hashlib.sha256(content).hexdigest(), len(content),
        lambda path: storage.upload(path, content, "token"),
    )
    assert not duplicate
    repository.mark_failed(USER, staged.id, "invalid_date", "Old parser rejected the workbook.")
    other_result, other_duplicate = repository.reserve(
        uuid4(), "book.xlsx", hashlib.sha256(content).hexdigest(), len(content),
        lambda _path: pytest.fail("another uploader must not replace the stored workbook"),
    )
    assert other_duplicate and other_result.status == "failed"

    imported, duplicate = ImportService(repository, storage).create_import(USER, "token", "book.xlsx", content)

    assert imported.id == staged.id and imported.status == "committed" and not duplicate
    assert len(repository.records) == storage.calls == repository.commit_calls == 1


def test_hash_hint_mismatch_rejected_before_storage() -> None:
    storage = MemoryStorage()
    service = ImportService(MemoryRepository(), storage)
    with pytest.raises(ImportFailure) as error:
        service.create_import(USER, "token", "book.xlsx", valid_bytes(), "0" * 64)
    assert error.value.code == "hash_mismatch"
    assert storage.calls == 0


class FakeResult:
    def __init__(self, value=None) -> None:
        self.value = value

    def scalars(self):
        return self

    def all(self):
        return [WORKSPACE]

    def mappings(self):
        return self

    def first(self):
        return self.value


class FakeSession:
    def __init__(self, _engine) -> None:
        self.statements: list[str] = []
        self.rolled_back = False
        self.committed = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    @contextmanager
    def begin(self):
        try:
            yield self
        except Exception:
            self.rolled_back = True
            raise
        else:
            self.committed = True

    def execute(self, statement, _params=None):
        sql = str(statement)
        self.statements.append(sql)
        if "for update" in sql:
            return FakeResult({"id": uuid4(), "status": "staged"})
        if "insert into public.source_rows" in sql:
            raise OperationalError("insert source", {}, Exception("simulated mid-transaction failure"))
        return FakeResult()


def test_mid_commit_sql_failure_rolls_back_version_and_all_rows(monkeypatch) -> None:
    sessions: list[FakeSession] = []

    def session_factory(engine):
        session = FakeSession(engine)
        sessions.append(session)
        return session

    monkeypatch.setattr(service_module, "Session", session_factory)
    from app.v2.imports.parser import parse_workbook

    with pytest.raises(OperationalError):
        PostgresImportRepository(object()).commit(USER, uuid4(), parse_workbook(valid_bytes()))  # type: ignore[arg-type]
    session = sessions[0]
    assert session.rolled_back and not session.committed
    assert any("insert into public.dataset_versions" in sql for sql in session.statements)
    assert any("insert into public.source_rows" in sql for sql in session.statements)
    assert not any("insert into public.transactions" in sql for sql in session.statements)
    assert not any("set status = 'committed'" in sql for sql in session.statements)


def test_reparse_import_appends_new_version_and_guards_uploader() -> None:
    repository, storage = MemoryRepository(), MemoryStorage()
    service = ImportService(repository, storage)
    imported, _ = service.create_import(USER, "token", "book.xlsx", valid_bytes())
    with pytest.raises(ImportFailure) as denied:
        service.reparse_import(uuid4(), "token", imported.id)
    assert denied.value.status_code == 403
    reparsed = service.reparse_import(USER, "token", imported.id)
    assert reparsed.id == imported.id
    assert reparsed.status == "committed"
    assert repository.version_calls == 1


class QueryRecorderResult:
    def __init__(self, scalar_val=None, scalars_list=None, mappings_list=None) -> None:
        self._scalar = scalar_val
        self._scalars = scalars_list if scalars_list is not None else []
        self._mappings = mappings_list if mappings_list is not None else []

    def scalar_one(self):
        return self._scalar

    def scalar_one_or_none(self):
        return self._scalar

    def scalars(self):
        return self

    def all(self):
        if self._mappings:
            return self._mappings
        return self._scalars

    def mappings(self):
        return self

    def first(self):
        return self._mappings[0] if self._mappings else None


class ScriptedSession:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[tuple[str, dict[str, object] | None]] = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    @contextmanager
    def begin(self):
        yield self

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append((sql, params))
        if "set_config('request.jwt.claim.sub'" in sql:
            return QueryRecorderResult()
        if "from public.workspace_members" in sql:
            return QueryRecorderResult(scalars_list=[WORKSPACE])
        return self._handler(sql, params or {})


def test_postgres_list_batches_summaries_for_committed_staged_failed_and_reparsed(monkeypatch) -> None:
    now = datetime.now(UTC)
    committed_id, reparsed_id, staged_id, failed_id = uuid4(), uuid4(), uuid4(), uuid4()
    batched_rows = [
        {
            "id": committed_id, "file_name": "one.xlsx", "status": "committed", "created_at": now,
            "error_code": None, "error_message": None,
            "source_row_count": 10, "transaction_count": 8,
            "income_total": Decimal("100.00"), "expense_total": Decimal("40.00"),
        },
        {
            "id": reparsed_id, "file_name": "reparsed.xlsx", "status": "committed", "created_at": now,
            "error_code": None, "error_message": None,
            "source_row_count": 15, "transaction_count": 12,
            "income_total": Decimal("250.50"), "expense_total": Decimal("75.25"),
        },
        {
            "id": staged_id, "file_name": "staged.xlsx", "status": "staged", "created_at": now,
            "error_code": None, "error_message": None,
            "source_row_count": 0, "transaction_count": 0,
            "income_total": 0, "expense_total": 0,
        },
        {
            "id": failed_id, "file_name": "failed.xlsx", "status": "failed", "created_at": now,
            "error_code": "no_transactions", "error_message": "No transactions found.",
            "source_row_count": 0, "transaction_count": 0,
            "income_total": 0, "expense_total": 0,
        },
    ]

    def handler(sql: str, params: dict[str, object]) -> QueryRecorderResult:
        if "select count(*) from public.imports" in sql:
            assert params == {"workspace_id": WORKSPACE}
            return QueryRecorderResult(scalar_val=4)
        if "left join lateral" in sql:
            assert params == {"workspace_id": WORKSPACE, "limit": 20, "offset": 0}
            assert "v.status = 'committed'" in sql
            assert "order by v.version_number desc" in sql
            return QueryRecorderResult(mappings_list=batched_rows)
        raise AssertionError(f"Unexpected SQL in batched list(): {sql}")

    sessions: list[ScriptedSession] = []
    monkeypatch.setattr(service_module, "Session", lambda _engine: sessions.append(ScriptedSession(handler)) or sessions[-1])

    page = PostgresImportRepository(object()).list(USER, 1, 20)  # type: ignore[arg-type]

    assert page.total == 4
    assert page.page == 1
    assert page.page_size == 20
    assert len(page.items) == 4
    assert [item.id for item in page.items] == [committed_id, reparsed_id, staged_id, failed_id]
    assert page.items[0].income_total == Decimal("100.00")
    assert page.items[1].transaction_count == 12
    assert page.items[2].status == "staged"
    assert page.items[2].income_total == Decimal("0")
    assert isinstance(page.items[2].income_total, Decimal)
    assert isinstance(page.items[2].source_row_count, int)
    assert page.items[3].status == "failed" and page.items[3].error_code == "no_transactions"
    assert len(sessions[0].calls) == 4
    assert not any("with latest as" in sql for sql, _ in sessions[0].calls)


def test_postgres_detail_filters_sort_scope_focus_trends_and_outliers(monkeypatch) -> None:
    import_id = uuid4()
    version_id = uuid4()
    tx_op_1, tx_nonop, tx_op_2 = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)

    meta_rows = [
        {"transaction_date": date(2025, 1, 5), "direction": "income", "amount": Decimal("500.00"),
         "description": "Rice sale", "category": "Other income"},
        {"transaction_date": date(2025, 2, 10), "direction": "expense", "amount": Decimal("100.00"),
         "description": "Diesel", "category": "Transport & fuel"},
        {"transaction_date": date(2025, 3, 15), "direction": "expense", "amount": Decimal("200.00"),
         "description": "SBI bank transfer", "category": "Compliance & bank"},
        {"transaction_date": date(2025, 4, 1), "direction": "income", "amount": Decimal("50.00"),
         "description": "Bran sale", "category": "Rice bran"},
        {"transaction_date": date(2002, 5, 1), "direction": "expense", "amount": Decimal("10.00"),
         "description": "Legacy entry", "category": "Other expenses"},
    ]

    def build_handler(mode: str):
        def handler(sql: str, params: dict[str, object]) -> QueryRecorderResult:
            if "with latest as" in sql:
                return QueryRecorderResult(mappings_list=[{
                    "id": import_id, "file_name": "mill.xlsx", "status": "committed", "created_at": now,
                    "error_code": None, "error_message": None,
                    "source_row_count": 6, "transaction_count": 5,
                    "income_total": Decimal("550.00"), "expense_total": Decimal("310.00"),
                }])
            if "select id from public.dataset_versions" in sql:
                return QueryRecorderResult(scalar_val=version_id)
            if "select distinct s.sheet_name" in sql:
                return QueryRecorderResult(scalars_list=["Expenses", "Income"])
            if "select t.transaction_date, t.direction, t.amount, t.description, t.category" in sql:
                return QueryRecorderResult(mappings_list=meta_rows)
            if "select count(*) from public.transactions t" in sql:
                assert params["q_pattern"] == r"%100\%\_%"
                assert params["direction"] == "income"
                assert params["sheet_name"] == "Income"
                assert params["category"] == "Other income"
                return QueryRecorderResult(scalar_val=6)
            if "row_number() over (order by t.amount desc, t.id desc)" in sql:
                assert params["focus_id"] == tx_op_1
                return QueryRecorderResult(scalar_val=5)
            if "limit :limit offset :offset" in sql and "from public.transactions t" in sql:
                assert params["limit"] == 2 and params["offset"] == 4
                return QueryRecorderResult(mappings_list=[{
                    "id": tx_op_1, "sheet_name": "Income", "row_number": 2,
                    "raw_cells": {"C": "=50*10"}, "transaction_date": date(2025, 1, 5),
                    "description": "Rice sale", "direction": "income",
                    "amount": Decimal("500.00"), "category": "Other income",
                }])
            if "select t.id, t.description" in sql:
                assert mode == "operating"
                return QueryRecorderResult(mappings_list=[
                    {"id": tx_op_1, "description": "Rice sale"},
                    {"id": tx_nonop, "description": "SBI bank transfer"},
                    {"id": tx_op_2, "description": "Diesel"},
                ])
            if "t.id = any(cast(:ids as uuid[]))" in sql:
                assert params["ids"] == [str(tx_op_2)]
                return QueryRecorderResult(mappings_list=[{
                    "id": tx_op_2, "sheet_name": "Expenses", "row_number": 4,
                    "raw_cells": {"C": "100.00"}, "transaction_date": date(2025, 2, 10),
                    "description": "Diesel", "direction": "expense",
                    "amount": Decimal("100.00"), "category": "Transport & fuel",
                }])
            if "from public.source_rows" in sql and "parse_status = 'excluded'" in sql:
                return QueryRecorderResult(mappings_list=[
                    {"sheet_name": "Income", "reason": "header_or_prelude", "count": 1},
                ])
            raise AssertionError(f"Unexpected SQL: {sql}")
        return handler

    monkeypatch.setattr(service_module, "Session", lambda _engine: ScriptedSession(build_handler("all")))
    repo = PostgresImportRepository(object())  # type: ignore[arg-type]
    detail_all = repo.detail(
        USER, import_id, page=1, page_size=2, focus_transaction_id=tx_op_1,
        q="100%_", direction="income", sheet="Income", sort="amount_desc",
        scope="all", category="Other income",
    )
    assert detail_all.page == 3
    assert detail_all.filtered_total == 6
    assert detail_all.available_sheets == ("Expenses", "Income")
    assert detail_all.operating_totals is not None
    assert detail_all.operating_totals.income == Decimal("550.00")
    assert detail_all.operating_totals.expense == Decimal("110.00")
    assert detail_all.non_operating_totals is not None
    assert detail_all.non_operating_totals.expense == Decimal("200.00")
    assert [t.period for t in detail_all.yearly_trends] == ["2002", "2025"]
    assert len(detail_all.monthly_trends) == 5
    assert detail_all.category_breakdown[0].category == "Other income"
    assert detail_all.date_outlier_years == (2002,)
    assert detail_all.date_outlier_count == 1
    assert detail_all.transactions[0].value_source == "formula_evaluated"

    monkeypatch.setattr(service_module, "Session", lambda _engine: ScriptedSession(build_handler("operating")))
    detail_op = repo.detail(USER, import_id, page=1, page_size=1, focus_transaction_id=tx_op_2, scope="operating")
    assert detail_op.filtered_total == 2
    assert detail_op.page == 2
    assert [tx.id for tx in detail_op.transactions] == [tx_op_2]

    with pytest.raises(ImportFailure) as missing_focus:
        repo.detail(USER, import_id, page=1, page_size=1, focus_transaction_id=tx_nonop, scope="operating")
    assert missing_focus.value.status_code == 404


def test_postgres_export_rows_scope_uses_two_step_id_cap_and_preserves_order(monkeypatch) -> None:
    import_id = uuid4()
    version_id = uuid4()
    now = datetime.now(UTC)
    id1, id2, id3, id4 = uuid4(), uuid4(), uuid4(), uuid4()

    monkeypatch.setattr(service_module, "MAX_EXPORT_ROWS", 2)

    def make_handler(candidate_rows: list[dict[str, object]]):
        def handler(sql: str, params: dict[str, object]) -> QueryRecorderResult:
            if "with latest as" in sql:
                return QueryRecorderResult(mappings_list=[{
                    "id": import_id, "file_name": "ledger.xlsx", "status": "committed", "created_at": now,
                    "error_code": None, "error_message": None,
                    "source_row_count": 4, "transaction_count": 4,
                    "income_total": Decimal("100.00"), "expense_total": Decimal("50.00"),
                }])
            if "select id from public.dataset_versions" in sql:
                return QueryRecorderResult(scalar_val=version_id)
            if "select t.id, t.description" in sql:
                assert "raw_cells" not in sql
                return QueryRecorderResult(mappings_list=candidate_rows)
            if "t.id = any(cast(:ids as uuid[]))" in sql:
                assert params["ids"] == [str(id2), str(id4)]
                # Return rows in reverse order to verify Python preserves selected_ids order.
                return QueryRecorderResult(mappings_list=[
                    {
                        "id": id4, "sheet_name": "Income", "row_number": 5,
                        "raw_cells": {"C": "30.00"}, "transaction_date": date(2025, 1, 4),
                        "description": "Bran sale", "direction": "income",
                        "amount": Decimal("30.00"), "category": "Rice bran",
                    },
                    {
                        "id": id2, "sheet_name": "Income", "row_number": 3,
                        "raw_cells": {"C": "20.00"}, "transaction_date": date(2025, 1, 2),
                        "description": "Rice sale", "direction": "income",
                        "amount": Decimal("20.00"), "category": "Other income",
                    },
                ])
            raise AssertionError(f"Unexpected SQL: {sql}")
        return handler

    sessions: list[ScriptedSession] = []
    candidates = [
        {"id": id1, "description": "SBI bank transfer"},
        {"id": id2, "description": "Rice sale"},
        {"id": id3, "description": "Gold loan EMI"},
        {"id": id4, "description": "Bran sale"},
        {"id": uuid4(), "description": "Husk sale"},
    ]
    monkeypatch.setattr(
        service_module, "Session",
        lambda _engine: sessions.append(ScriptedSession(make_handler(candidates))) or sessions[-1],
    )
    repo = PostgresImportRepository(object())  # type: ignore[arg-type]
    file_name, rows = repo.export_rows(USER, import_id, scope="operating")
    assert file_name == "ledger.xlsx"
    assert [row.id for row in rows] == [id2, id4]
    assert [row.cash_flow_scope for row in rows] == ["operating", "operating"]

    # Empty scope match returns () without hitting Postgres for full rows.
    sessions.clear()
    monkeypatch.setattr(
        service_module, "Session",
        lambda _engine: sessions.append(ScriptedSession(make_handler([{"id": id2, "description": "Rice sale"}]))) or sessions[-1],
    )
    file_name_empty, rows_empty = repo.export_rows(USER, import_id, scope="non_operating")
    assert file_name_empty == "ledger.xlsx"
    assert rows_empty == ()
    assert not any("any(cast(:ids as uuid[]))" in sql for sql, _ in sessions[0].calls)

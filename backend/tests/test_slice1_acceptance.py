"""Black-box Slice 1 acceptance test: synthetic .xlsx -> parse -> AnalysisTools/chat_graph -> repo contracts."""

from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from uuid import UUID, uuid4

from openpyxl import Workbook

import app.v2.imports.repository as import_service_module
from app.v2.ai.chat_graph import ToolDispatcher, run_turn
from app.v2.ai.openrouter import ModelReply, ModelToolCall
from app.v2.ai.tools import MAX_ROWS, AnalysisTools, DatasetSnapshot, LedgerRow
from app.v2.imports.parser import parse_workbook
from app.v2.imports.service import PostgresImportRepository

USER = UUID("a84e07a2-c26b-4830-95a0-eb92fd56f02d")
WORKSPACE = UUID("54891ac8-d297-43c4-b654-b984cf81c92b")
IMPORT_ID = UUID("11111111-2222-3333-4444-555555555555")
VERSION_ID = UUID("66666666-7777-8888-9999-aaaaaaaaaaaa")


def _build_synthetic_xlsx() -> bytes:
    wb = Workbook()
    ledger = wb.active
    assert ledger is not None
    ledger.title = "Ledger"
    ledger.append(["Date", "Description", "Debit", "Credit"])
    ledger.append(["01/09/2026", "Zero debit check", "0.00", None])
    ledger.append(["02/09/2026", "Rice bran sale", "0.00", "250.50"])
    ledger.append(["03/09/2026", "SBI bank transfer", "100.00", "0.00"])
    ledger.append([None, "Subtotal", "100.00", "250.50"])
    ledger.append([None, "Sub Total", "100.00", "250.50"])

    expenses = wb.create_sheet("Expenses")
    expenses.append(["Date", "Description", "Amount"])
    expenses.append(["04/09/2026", "రైతు diesel fill", "=100+25"])
    expenses.append(["05/09/2026", "Diesel refund", "(25.00)"])

    buf = BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


class _ParsedDatasetReader:
    def __init__(self, rows: tuple[LedgerRow, ...], excluded_count: int) -> None:
        self._rows = rows
        self._excluded_count = excluded_count

    def load(self, user_id: UUID, version_id: UUID) -> DatasetSnapshot:
        assert user_id == USER and version_id == VERSION_ID
        return DatasetSnapshot(VERSION_ID, IMPORT_ID, self._rows, self._excluded_count, 0)


class _SessionResult:
    def __init__(self, scalar=None, scalars_list=None, mappings_list=None) -> None:
        self._scalar = scalar
        self._scalars = scalars_list if scalars_list is not None else []
        self._mappings = mappings_list if mappings_list is not None else []

    def scalar_one(self):
        return self._scalar

    def scalar_one_or_none(self):
        return self._scalar

    def scalars(self):
        return self

    def all(self):
        return self._mappings if self._mappings else self._scalars

    def mappings(self):
        return self

    def first(self):
        return self._mappings[0] if self._mappings else None


class _ScriptedSession:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    @contextmanager
    def begin(self):
        yield self

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append(sql)
        if "set_config('request.jwt.claim.sub'" in sql:
            return _SessionResult()
        if "from public.workspace_members" in sql:
            return _SessionResult(scalars_list=[WORKSPACE])
        return self._handler(sql, params or {})


def test_slice1_end_to_end_synthetic_workbook_parse_ai_and_repo_contracts(monkeypatch) -> None:
    parsed = parse_workbook(_build_synthetic_xlsx())

    # B6: explicit 0.00 split debit is zero_amount (not missing_amount), Subtotal/Sub Total excluded.
    assert str(parsed.income_total) == "275.50"
    assert str(parsed.expense_total) == "225.00"
    excluded_by_desc = {
        (row.sheet_name, row.raw_cells.get("B")): row.reason
        for row in parsed.excluded_rows
    }
    assert excluded_by_desc[("Ledger", "Zero debit check")] == "zero_amount"
    assert excluded_by_desc[("Ledger", "Subtotal")] == "total_or_balance"
    assert excluded_by_desc[("Ledger", "Sub Total")] == "total_or_balance"

    ledger_rows = tuple(
        LedgerRow(
            id=uuid4(),
            source_row_id=uuid4(),
            transaction_date=row.transaction_date,
            description=row.description,
            direction=row.direction,
            amount=row.amount,
            category=row.category,
            source_sheet=row.sheet_name,
            source_row=row.row_number,
        )
        for row in parsed.rows
    )

    # B5: empty-string filters normalized, cursor up to MAX_ROWS allowed, and anomalies tool overflow synthesizes.
    tools = AnalysisTools(_ParsedDatasetReader(ledger_rows, len(parsed.excluded_rows)), USER)
    unfiltered = tools.get_transactions(
        VERSION_ID,
        filters={"start": "", "end": "", "direction": "", "category": ""},
        cursor=0,
        limit=20,
    )
    assert unfiltered["total"] == 4
    assert tools.get_transactions(VERSION_ID, cursor=MAX_ROWS, limit=10)["items"] == []

    operating = tools.summarize_by_period(VERSION_ID, "year", "operating")
    assert operating["periods"] == [
        {"period": "2026", "income": "275.50", "expense": "125.00", "net_cash_flow": "150.50", "transaction_count": 3},
    ]

    choices: list[str] = []

    class _OverflowRecoveringModel:
        def complete(self, _messages, _tools, tool_choice: str) -> ModelReply:
            choices.append(tool_choice)
            if tool_choice == "none":
                return ModelReply(
                    'Verified <cite ref="T2.transaction_count">4</cite> canonical transactions.',
                    (),
                )
            return ModelReply(
                "",
                tuple(ModelToolCall(f"x{i}", "get_data_quality", {}) for i in range(5)),
            )

    turn = run_turn(
        mode="anomalies",
        history=[{"role": "user", "content": "Inspect workbook"}],
        dispatcher=ToolDispatcher(tools, VERSION_ID),
        model=_OverflowRecoveringModel(),
    )
    assert turn.kind == "normal"
    assert choices == ["auto", "none"]
    assert [seg.text for seg in turn.segments if seg.ref] == ["4"]

    # I1: batched list() and two-step operating-scope export_rows() preserve exact Decimal ledger values.
    now = datetime.now(UTC)
    db_rows = [
        {
            "id": row.id,
            "sheet_name": row.source_sheet,
            "row_number": row.source_row,
            "raw_cells": {"B": row.description, "C": str(row.amount)},
            "transaction_date": row.transaction_date,
            "description": row.description,
            "direction": row.direction,
            "amount": row.amount,
            "category": row.category,
        }
        for row in ledger_rows
    ]

    def handler(sql: str, params: dict[str, object]) -> _SessionResult:
        if "select count(*) from public.imports" in sql:
            return _SessionResult(scalar=1)
        if "left join lateral" in sql:
            return _SessionResult(mappings_list=[{
                "id": IMPORT_ID,
                "file_name": "synthetic.xlsx",
                "status": "committed",
                "created_at": now,
                "error_code": None,
                "error_message": None,
                "source_row_count": len(parsed.rows) + len(parsed.excluded_rows),
                "transaction_count": len(parsed.rows),
                "income_total": parsed.income_total,
                "expense_total": parsed.expense_total,
            }])
        if "with latest as" in sql:
            return _SessionResult(mappings_list=[{
                "id": IMPORT_ID,
                "file_name": "synthetic.xlsx",
                "status": "committed",
                "created_at": now,
                "error_code": None,
                "error_message": None,
                "source_row_count": len(parsed.rows) + len(parsed.excluded_rows),
                "transaction_count": len(parsed.rows),
                "income_total": parsed.income_total,
                "expense_total": parsed.expense_total,
            }])
        if "select id from public.dataset_versions" in sql:
            return _SessionResult(scalar=VERSION_ID)
        if "select t.id, t.description" in sql:
            assert "raw_cells" not in sql
            return _SessionResult(mappings_list=[
                {"id": item["id"], "description": item["description"]}
                for item in db_rows
            ])
        if "t.id = any(cast(:ids as uuid[]))" in sql:
            selected = set(params["ids"])  # type: ignore[arg-type]
            return _SessionResult(mappings_list=[item for item in db_rows if str(item["id"]) in selected])
        raise AssertionError(f"Unexpected SQL: {sql}")

    sessions: list[_ScriptedSession] = []
    monkeypatch.setattr(
        import_service_module,
        "Session",
        lambda _engine: sessions.append(_ScriptedSession(handler)) or sessions[-1],
    )
    repo = PostgresImportRepository(object())  # type: ignore[arg-type]

    listed = repo.list(USER, 1, 20)
    assert len(listed.items) == 1
    assert listed.items[0].income_total == Decimal("275.50")
    assert listed.items[0].expense_total == Decimal("225.00")

    file_name, exported = repo.export_rows(USER, IMPORT_ID, scope="operating")
    assert file_name == "synthetic.xlsx"
    assert [row.description for row in exported] == [
        "Rice bran sale",
        "రైతు diesel fill",
        "Diesel refund",
    ]
    assert all(row.cash_flow_scope == "operating" for row in exported)

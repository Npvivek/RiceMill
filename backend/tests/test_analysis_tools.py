from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from app.v2.ai.tools import (
    MAX_ROWS, AnalysisInputError, AnalysisTools, CachingDatasetReader, DatasetSnapshot, LedgerRow,
)

USER = uuid4()
OTHER = uuid4()
VERSION = uuid4()
IMPORT = uuid4()


class SeededReader:
    def __init__(self, rows):
        self.rows = tuple(rows)
        self.calls = 0

    def load(self, user_id, version_id):
        self.calls += 1
        if user_id != USER or version_id != VERSION:
            raise PermissionError("Foreign or uncommitted dataset")
        return DatasetSnapshot(VERSION, IMPORT, self.rows, 1, 0)


def row(day, direction, amount, description="rice", category="Sales"):
    return LedgerRow(uuid4(), uuid4(), date(2026, 9, day), description, direction,
                     Decimal(amount), category, "Sheet1", day)


def test_cash_flow_uses_decimal_and_never_calls_it_profit():
    reader = SeededReader([row(1, "income", "0.10"), row(2, "income", "0.20"),
                           row(3, "expense", "0.05")])
    tools = AnalysisTools(reader, USER)
    result = tools.summarize_cash_flow(VERSION, (date(2026, 9, 1), date(2026, 9, 30)))
    assert result["income"] == "0.30"
    assert result["expense"] == "0.05"
    assert result["net_cash_flow"] == "0.25"
    assert "not profit" in result["limitation"]
    assert len(result["sample_source_refs"]) == 3


def test_zero_baseline_is_undefined_and_unequal_periods_rejected():
    tools = AnalysisTools(SeededReader([row(20, "income", "10.00")]), USER)
    result = tools.compare_periods(VERSION, (date(2026, 9, 1), date(2026, 9, 7)),
                                   (date(2026, 9, 15), date(2026, 9, 21)))
    assert result["percent_change"] is None
    assert "Zero baseline" in result["percent_change_reason"]
    assert result["incomplete_months"] is True
    with pytest.raises(AnalysisInputError):
        tools.compare_periods(VERSION, (date(2026, 9, 1), date(2026, 9, 7)),
                              (date(2026, 9, 15), date(2026, 9, 22)))


def test_duplicate_unusual_and_category_results_are_bounded():
    rows = [row(1, "income", "10.00") for _ in range(6)]
    rows.append(row(2, "expense", "100.00", "repair", "Maintenance"))
    tools = AnalysisTools(SeededReader(rows), USER)
    assert len(tools.find_duplicate_candidates(VERSION)["candidates"]) == 1
    unusual = tools.find_unusual_entries(VERSION, {"multiplier": "3"})
    assert unusual["candidates"][0]["amount"] == "100.00"
    categories = tools.breakdown_by_category(VERSION, (date(2026, 9, 1), date(2026, 9, 30)))
    assert categories["categories"][0]["amount"] == "100.00"
    assert len(tools.get_transactions(VERSION, cursor=0, limit=2)["items"]) == 2
    with pytest.raises(AnalysisInputError):
        tools.get_transactions(VERSION, limit=101)
    with pytest.raises(AnalysisInputError):
        tools.find_unusual_entries(VERSION, {"multiplier": "100"})
    with pytest.raises(AnalysisInputError):
        tools.find_unusual_entries(VERSION, {"multiplier": "NaN"})


def test_each_tool_rechecks_authorized_committed_version():
    reader = SeededReader([])
    tools = AnalysisTools(reader, OTHER)
    calls = (
        lambda: tools.get_data_quality(VERSION),
        lambda: tools.summarize_cash_flow(VERSION, (date(2026, 9, 1), date(2026, 9, 2))),
        lambda: tools.compare_periods(VERSION, (date(2026, 9, 1), date(2026, 9, 2)),
                                      (date(2026, 9, 3), date(2026, 9, 4))),
        lambda: tools.breakdown_by_category(VERSION, (date(2026, 9, 1), date(2026, 9, 2))),
        lambda: tools.get_transactions(VERSION),
        lambda: tools.find_duplicate_candidates(VERSION),
        lambda: tools.find_unusual_entries(VERSION, {}),
        lambda: tools.summarize_by_period(VERSION, "year", "all"),
    )
    for call in calls:
        with pytest.raises(PermissionError):
            call()
    assert reader.calls == len(calls)


def test_wide_date_span_with_year_typo_does_not_crash_cash_flow_summary():
    typo_row = LedgerRow(uuid4(), uuid4(), date(2002, 6, 11), "old typo", "income",
                         Decimal("10.00"), "Other", "Revenue", 2)
    recent_row = LedgerRow(uuid4(), uuid4(), date(2026, 12, 2), "recent", "income",
                           Decimal("20.00"), "Other", "Revenue", 3)
    tools = AnalysisTools(SeededReader([typo_row, recent_row]), USER)
    result = tools.summarize_cash_flow(VERSION, (date(2002, 6, 11), date(2026, 12, 2)))
    assert result["income"] == "30.00"
    assert result["transaction_count"] == 2


def test_get_transactions_query_filter_returns_exact_count_and_totals():
    rows = [
        row(1, "income", "100.00", "Bran sale to ravi", "Rice bran"),
        row(2, "expense", "25.00", "bran loading", "Labour & wages"),
        row(3, "income", "50.00", "weighbridge", "Weighbridge"),
    ]
    tools = AnalysisTools(SeededReader(rows), USER)
    result = tools.get_transactions(VERSION, filters={"query": "bran"}, limit=20)
    assert result["total"] == 2
    assert result["matching_income"] == "100.00"
    assert result["matching_expense"] == "25.00"
    assert result["matching_net"] == "75.00"


def test_summarize_by_period_groups_exact_decimal_with_scope_filter():
    rows = [
        LedgerRow(uuid4(), uuid4(), date(2024, 1, 10), "Rice bran sale", "income",
                  Decimal("100.10"), "Rice bran", "Revenue", 2),
        LedgerRow(uuid4(), uuid4(), date(2024, 1, 15), "BG margin", "income",
                  Decimal("500.00"), "Other", "Revenue", 3),
        LedgerRow(uuid4(), uuid4(), date(2024, 2, 5), "Diesel", "expense",
                  Decimal("20.05"), "Fuel", "Summary", 4),
        LedgerRow(uuid4(), uuid4(), date(2025, 3, 1), "Gold Loan repayment", "expense",
                  Decimal("50.00"), "Other", "Summary", 5),
    ]
    tools = AnalysisTools(SeededReader(rows), USER)
    yearly_all = tools.summarize_by_period(VERSION, "year", "all")
    assert [p["period"] for p in yearly_all["periods"]] == ["2024", "2025"]
    assert yearly_all["periods"][0]["income"] == "600.10"
    assert yearly_all["periods"][0]["expense"] == "20.05"
    assert yearly_all["periods"][0]["net_cash_flow"] == "580.05"
    yearly_op = tools.summarize_by_period(VERSION, "year", "operating")
    assert [p["period"] for p in yearly_op["periods"]] == ["2024"]
    assert yearly_op["periods"][0]["income"] == "100.10"
    assert yearly_op["periods"][0]["expense"] == "20.05"
    monthly_non = tools.summarize_by_period(VERSION, "month", "non_operating")
    assert [p["period"] for p in monthly_non["periods"]] == ["2024-01", "2025-03"]
    assert monthly_non["periods"][0]["income"] == "500.00"
    assert monthly_non["periods"][1]["expense"] == "50.00"
    with pytest.raises(AnalysisInputError):
        tools.summarize_by_period(VERSION, "week", "all")  # type: ignore[arg-type]
    with pytest.raises(AnalysisInputError):
        tools.summarize_by_period(VERSION, "year", "bad")  # type: ignore[arg-type]


def test_caching_dataset_reader_loads_inner_repository_once_per_turn():
    reader = SeededReader([row(1, "income", "10.00"), row(2, "expense", "5.00")])
    cached = CachingDatasetReader(reader)
    tools = AnalysisTools(cached, USER)
    assert tools.get_data_quality(VERSION)["transaction_count"] == 2
    assert tools.summarize_cash_flow(VERSION, (date(2026, 9, 1), date(2026, 9, 30)))["net_cash_flow"] == "5.00"
    assert tools.summarize_by_period(VERSION, "year", "all")["periods"][0]["income"] == "10.00"
    assert reader.calls == 1


def test_get_transactions_normalizes_empty_filters_and_allows_cursor_up_to_max_rows():
    rows = [
        row(1, "income", "100.00", "Bran sale", "Rice bran"),
        row(2, "expense", "25.00", "Diesel", "Fuel"),
    ]
    tools = AnalysisTools(SeededReader(rows), USER)
    unfiltered = tools.get_transactions(
        VERSION,
        filters={"start": "", "end": "   ", "direction": "", "category": "  ", "query": "  "},
    )
    assert unfiltered["total"] == 2
    assert unfiltered["matching_income"] == "100.00"
    assert unfiltered["matching_expense"] == "25.00"

    trimmed = tools.get_transactions(
        VERSION,
        filters={"start": " 2026-09-01 ", "end": "", "direction": " income ", "category": " Rice bran "},
    )
    assert trimmed["total"] == 1
    assert trimmed["items"][0]["description"] == "Bran sale"

    with pytest.raises(AnalysisInputError, match="direction"):
        tools.get_transactions(VERSION, filters={"direction": "refund"})

    at_limit = tools.get_transactions(VERSION, cursor=MAX_ROWS, limit=10)
    assert at_limit["items"] == []
    assert at_limit["total"] == 2
    with pytest.raises(AnalysisInputError, match="bounds"):
        tools.get_transactions(VERSION, cursor=MAX_ROWS + 1, limit=10)

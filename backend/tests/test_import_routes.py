"""Each import route returns the declared HTTP contract without a live database."""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.v2.api.routes.imports import get_import_service
from app.v2.auth import AuthenticatedUser, get_current_user
from app.v2.imports.models import (
    CategorySummaryItem, ImportDetail, ImportPage, ImportResult, PeriodTrendItem, ScopeTotals,
    TransactionRecord,
)
from tests.test_import_parser import workbook_bytes

USER = uuid4()
IMPORT = uuid4()
TRANSACTION = uuid4()


def record() -> ImportResult:
    return ImportResult(IMPORT, "book.xlsx", "committed", 2, 1, Decimal("12.50"), Decimal("0.00"),
                        datetime.now(UTC))


class FakeService:
    def __init__(self) -> None:
        self.user_ids = []
        self.last_filters: dict[str, object] = {}

    def create_import(self, user_id, token, name, content, proposed_hash=None):
        self.user_ids.append(user_id)
        assert token == "session-token" and name == "book.xlsx"
        assert content and proposed_hash is None
        return record(), False

    def list_imports(self, user_id, page, page_size):
        self.user_ids.append(user_id)
        return ImportPage((record(),), page, page_size, 1)

    def get_import(self, user_id, import_id, page, page_size, focus_transaction_id=None,
                   q=None, direction=None, sheet=None, sort="date_desc", scope="all",
                   category=None, include_summary=True):
        self.user_ids.append(user_id)
        self.last_filters = {"focus": focus_transaction_id, "q": q, "direction": direction,
                             "sheet": sheet, "sort": sort, "scope": scope, "category": category,
                             "include_summary": include_summary}
        assert import_id == IMPORT
        transaction = TransactionRecord(TRANSACTION, "Income", 2, date(2026, 9, 1),
                                        "Rice sale", "income", Decimal("12.50"), "Other income",
                                        cash_flow_scope="operating")
        operating = ScopeTotals(Decimal("12.50"), Decimal("0.00"), Decimal("12.50"), 1)
        non_operating = ScopeTotals(Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), 0)
        trend = PeriodTrendItem("2026", Decimal("12.50"), Decimal("0.00"), Decimal("12.50"), 1,
                                Decimal("12.50"), Decimal("0.00"), Decimal("12.50"))
        month_trend = PeriodTrendItem("2026-09", Decimal("12.50"), Decimal("0.00"), Decimal("12.50"), 1,
                                      Decimal("12.50"), Decimal("0.00"), Decimal("12.50"))
        cat = CategorySummaryItem("Other income", "income", Decimal("12.50"), 1, Decimal("12.50"), 1)
        return ImportDetail(record(), (transaction,), page, page_size, 1,
                            available_sheets=("Income",), filtered_total=1,
                            operating_totals=operating, non_operating_totals=non_operating,
                            yearly_trends=(trend,), monthly_trends=(month_trend,),
                            category_breakdown=(cat,), date_outlier_years=(2002,), date_outlier_count=1)

    def export_import_csv(self, user_id, import_id, *, q=None, direction=None, sheet=None,
                          sort="date_desc", scope="all", category=None):
        self.user_ids.append(user_id)
        self.last_filters = {"q": q, "direction": direction, "sheet": sheet,
                             "sort": sort, "scope": scope, "category": category}
        assert import_id == IMPORT
        row = TransactionRecord(TRANSACTION, "Income", 2, date(2026, 9, 1),
                                "=CMD|evil", "income", Decimal("12.50"), "+Bonus",
                                value_source="literal", cash_flow_scope="operating")
        return "My Book.xlsx", (row,)

    def reparse_import(self, user_id, token, import_id):
        self.user_ids.append(user_id)
        assert token == "session-token" and import_id == IMPORT
        return record()


def client_for(service: FakeService) -> TestClient:
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(str(USER), None)
    app.dependency_overrides[get_import_service] = lambda: service
    return TestClient(app)


def test_post_import_returns_created_summary() -> None:
    service = FakeService()
    try:
        response = client_for(service).post(
            "/v2/imports", files={"file": ("book.xlsx", workbook_bytes("Income", [
                ["Date", "Description", "Amount"], ["01/09/2026", "Rice sale", "12.50"],
            ]), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers={"Authorization": "Bearer session-token"},
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 201
    assert response.json()["id"] == str(IMPORT)
    assert response.json()["income_total"] == "12.50"
    assert service.user_ids == [USER]


def test_get_imports_returns_paginated_list() -> None:
    service = FakeService()
    try:
        response = client_for(service).get("/v2/imports?page=2&page_size=10")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["page"] == 2
    assert response.json()["items"][0]["id"] == str(IMPORT)
    assert service.user_ids == [USER]


def test_get_import_returns_paginated_transactions() -> None:
    service = FakeService()
    try:
        response = client_for(service).get(f"/v2/imports/{IMPORT}?page=1&page_size=5")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["transactions"][0]["amount"] == "12.50"
    assert response.json()["import_record"]["id"] == str(IMPORT)
    assert response.json()["available_sheets"] == ["Income"]
    assert response.json()["filtered_total"] == 1
    assert response.json()["operating_totals"]["income"] == "12.50"
    assert response.json()["non_operating_totals"]["transaction_count"] == 0
    assert response.json()["yearly_trends"][0]["period"] == "2026"
    assert response.json()["monthly_trends"][0]["period"] == "2026-09"
    assert response.json()["category_breakdown"][0]["category"] == "Other income"
    assert response.json()["date_outlier_years"] == [2002]
    assert response.json()["date_outlier_count"] == 1
    assert response.json()["transactions"][0]["cash_flow_scope"] == "operating"
    assert service.user_ids == [USER]


def test_get_import_forwards_filters_and_rejects_invalid_sort_or_scope() -> None:
    service = FakeService()
    try:
        ok = client_for(service).get(
            f"/v2/imports/{IMPORT}?q=Rice&direction=income&sheet=Income"
            "&sort=amount_desc&scope=operating&category=Other%20income&include_summary=false"
        )
        bad_sort = client_for(service).get(f"/v2/imports/{IMPORT}?sort=drop_table")
        bad_scope = client_for(service).get(f"/v2/imports/{IMPORT}?scope=invalid")
    finally:
        app.dependency_overrides.clear()
    assert ok.status_code == 200
    assert service.last_filters == {"focus": None, "q": "Rice", "direction": "income",
                                    "sheet": "Income", "sort": "amount_desc",
                                    "scope": "operating", "category": "Other income",
                                    "include_summary": False}
    assert bad_sort.status_code == 422
    assert bad_scope.status_code == 422


def test_export_import_csv_neutralizes_formulas_and_sets_headers() -> None:
    service = FakeService()
    try:
        response = client_for(service).get(
            f"/v2/imports/{IMPORT}/export.csv?scope=operating&category=Other%20income"
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["cache-control"] == "no-store"
    assert 'filename="My_Book-ledger.csv"' in response.headers["content-disposition"]
    lines = response.text.strip().splitlines()
    assert lines[0] == "date,description,direction,amount,category,scope,value_source,sheet,row"
    assert "'=CMD|evil" in lines[1]
    assert "'+Bonus" in lines[1]
    assert ",12.50," in lines[1]
    assert service.last_filters["scope"] == "operating"
    assert service.last_filters["category"] == "Other income"


def test_reparse_import_requires_bearer_and_returns_updated_summary() -> None:
    service = FakeService()
    try:
        unauth = client_for(service).post(f"/v2/imports/{IMPORT}/reparse")
        ok = client_for(service).post(
            f"/v2/imports/{IMPORT}/reparse",
            headers={"Authorization": "Bearer session-token"},
        )
    finally:
        app.dependency_overrides.clear()
    assert unauth.status_code == 401
    assert ok.status_code == 200
    assert ok.json()["id"] == str(IMPORT)
    assert ok.json()["status"] == "committed"

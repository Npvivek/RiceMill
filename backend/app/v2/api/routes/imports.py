"""HTTP boundary for the synchronous, workspace-scoped import flow."""

import csv
import io
import re
from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel

from app.v2.auth import AuthenticatedUser, bearer_scheme, get_current_user
from app.v2.config import Settings, get_settings
from app.v2.db import runtime_engine
from app.v2.imports.models import (
    CashFlowScope, CategorySummaryItem, Direction, ExcludedSummaryItem, ImportDetail, ImportFailure,
    ImportPage, ImportResult, PeriodTrendItem, ScopeTotals, SortOrder, TransactionRecord,
)
from app.v2.imports.parser import MAX_COMPRESSED_BYTES
from app.v2.imports.service import ImportService, PostgresImportRepository, SupabaseStorageGateway

router = APIRouter()


class ImportSummaryResponse(BaseModel):
    id: UUID
    file_name: str
    status: str
    source_row_count: int
    transaction_count: int
    income_total: str
    expense_total: str
    created_at: datetime
    error_code: str | None
    error_message: str | None


class ImportPageResponse(BaseModel):
    items: list[ImportSummaryResponse]
    page: int
    page_size: int
    total: int


class TransactionResponse(BaseModel):
    id: UUID
    source_sheet: str
    source_row: int
    transaction_date: date
    description: str
    direction: str
    amount: str
    category: str
    value_source: str = "literal"
    cash_flow_scope: str = "operating"


class ScopeTotalsResponse(BaseModel):
    income: str
    expense: str
    net: str
    transaction_count: int


class PeriodTrendItemResponse(BaseModel):
    period: str
    income: str
    expense: str
    net: str
    transaction_count: int
    operating_income: str
    operating_expense: str
    operating_net: str


class CategorySummaryItemResponse(BaseModel):
    category: str
    direction: str
    total: str
    transaction_count: int
    operating_total: str
    operating_count: int


class ExcludedSummaryItemResponse(BaseModel):
    sheet_name: str
    reason: str
    count: int


class ImportDetailResponse(BaseModel):
    import_record: ImportSummaryResponse
    dataset_version_id: UUID | None
    transactions: list[TransactionResponse]
    excluded_summary: list[ExcludedSummaryItemResponse] = []
    available_sheets: list[str] = []
    filtered_total: int = 0
    operating_totals: ScopeTotalsResponse | None = None
    non_operating_totals: ScopeTotalsResponse | None = None
    yearly_trends: list[PeriodTrendItemResponse] = []
    monthly_trends: list[PeriodTrendItemResponse] = []
    category_breakdown: list[CategorySummaryItemResponse] = []
    date_outlier_years: list[int] = []
    date_outlier_count: int = 0
    page: int
    page_size: int
    total: int


class ImportErrorResponse(BaseModel):
    code: str
    message: str
    retryable: bool
    import_id: UUID | None = None


def _summary(result: ImportResult) -> ImportSummaryResponse:
    return ImportSummaryResponse(
        id=result.id, file_name=result.file_name, status=result.status,
        source_row_count=result.source_row_count, transaction_count=result.transaction_count,
        income_total=f"{result.income_total:.2f}", expense_total=f"{result.expense_total:.2f}",
        created_at=result.created_at, error_code=result.error_code, error_message=result.error_message,
    )


def _transaction(record: TransactionRecord) -> TransactionResponse:
    return TransactionResponse(
        id=record.id, source_sheet=record.source_sheet, source_row=record.source_row,
        transaction_date=record.transaction_date, description=record.description,
        direction=record.direction, amount=f"{record.amount:.2f}", category=record.category,
        value_source=record.value_source, cash_flow_scope=record.cash_flow_scope,
    )


def _scope_totals(totals: ScopeTotals | None) -> ScopeTotalsResponse | None:
    if totals is None:
        return None
    return ScopeTotalsResponse(
        income=f"{totals.income:.2f}",
        expense=f"{totals.expense:.2f}",
        net=f"{totals.net:.2f}",
        transaction_count=totals.transaction_count,
    )


def _period_trends(items: tuple[PeriodTrendItem, ...]) -> list[PeriodTrendItemResponse]:
    return [
        PeriodTrendItemResponse(
            period=item.period,
            income=f"{item.income:.2f}",
            expense=f"{item.expense:.2f}",
            net=f"{item.net:.2f}",
            transaction_count=item.transaction_count,
            operating_income=f"{item.operating_income:.2f}",
            operating_expense=f"{item.operating_expense:.2f}",
            operating_net=f"{item.operating_net:.2f}",
        )
        for item in items
    ]


def _category_breakdown(items: tuple[CategorySummaryItem, ...]) -> list[CategorySummaryItemResponse]:
    return [
        CategorySummaryItemResponse(
            category=item.category,
            direction=item.direction,
            total=f"{item.total:.2f}",
            transaction_count=item.transaction_count,
            operating_total=f"{item.operating_total:.2f}",
            operating_count=item.operating_count,
        )
        for item in items
    ]


def _safe_csv_cell(value: str | int) -> str:
    text_value = str(value)
    if text_value and text_value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text_value}"
    return text_value


def _excluded_summary(items: tuple[ExcludedSummaryItem, ...]) -> list[ExcludedSummaryItemResponse]:
    return [ExcludedSummaryItemResponse(sheet_name=item.sheet_name, reason=item.reason, count=item.count)
            for item in items]


def _failure(error: ImportFailure) -> JSONResponse:
    body = ImportErrorResponse(
        code=error.code, message=error.message, retryable=error.retryable, import_id=error.import_id,
    )
    return JSONResponse(status_code=error.status_code, content=body.model_dump(mode="json"))


def get_import_service(settings: Settings = Depends(get_settings)) -> ImportService:
    if not settings.runtime_database_url:
        raise HTTPException(status_code=503, detail="Import database is not configured.")
    try:
        engine = runtime_engine(settings.runtime_database_url, settings.app_environment)
        storage = SupabaseStorageGateway(settings.supabase_url, settings.supabase_publishable_key)
    except (ValueError, ImportFailure) as error:
        raise HTTPException(status_code=503, detail="Import service is not configured.") from error
    return ImportService(PostgresImportRepository(engine), storage)


@router.post("/imports", response_model=ImportSummaryResponse, status_code=201,
             responses={200: {"model": ImportSummaryResponse}, 403: {"model": ImportErrorResponse},
                        413: {"model": ImportErrorResponse, "description": "Workbook Too Large"},
                        422: {"model": ImportErrorResponse, "description": "Invalid Workbook"},
                        503: {"model": ImportErrorResponse}})
def upload_import(
    response: Response,
    file: UploadFile = File(...),
    file_hash: str | None = Form(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    service: ImportService = Depends(get_import_service),
) -> ImportSummaryResponse | JSONResponse:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Sign in to upload a workbook.")
    try:
        content = file.file.read(MAX_COMPRESSED_BYTES + 1)
        result, duplicate = service.create_import(UUID(user.id), credentials.credentials,
                                                  file.filename or "", content, file_hash)
    except ImportFailure as error:
        return _failure(error)
    finally:
        file.file.close()
    response.status_code = 200 if duplicate else 201
    return _summary(result)


@router.get("/imports", response_model=ImportPageResponse,
            responses={403: {"model": ImportErrorResponse}, 503: {"model": ImportErrorResponse}})
def list_imports(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
    service: ImportService = Depends(get_import_service),
) -> ImportPageResponse | JSONResponse:
    try:
        result: ImportPage = service.list_imports(UUID(user.id), page, page_size)
    except ImportFailure as error:
        return _failure(error)
    return ImportPageResponse(items=[_summary(item) for item in result.items],
                              page=result.page, page_size=result.page_size, total=result.total)


@router.get("/imports/{import_id}", response_model=ImportDetailResponse,
            responses={403: {"model": ImportErrorResponse}, 404: {"model": ImportErrorResponse},
                       503: {"model": ImportErrorResponse}})
def get_import(
    import_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    focus_transaction_id: UUID | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    direction: Direction | None = Query(default=None),
    sheet: str | None = Query(default=None, max_length=120),
    sort: SortOrder = Query(default="date_desc"),
    scope: CashFlowScope = Query(default="all"),
    category: str | None = Query(default=None, max_length=120),
    include_summary: bool = Query(default=True),
    user: AuthenticatedUser = Depends(get_current_user),
    service: ImportService = Depends(get_import_service),
) -> ImportDetailResponse | JSONResponse:
    try:
        if (focus_transaction_id is None and q is None and direction is None
                and sheet is None and sort == "date_desc" and scope == "all"
                and category is None and include_summary):
            result: ImportDetail = service.get_import(UUID(user.id), import_id, page, page_size)
        else:
            result = service.get_import(UUID(user.id), import_id, page, page_size, focus_transaction_id,
                                        q=q, direction=direction, sheet=sheet, sort=sort, scope=scope,
                                        category=category, include_summary=include_summary)
    except ImportFailure as error:
        return _failure(error)
    return ImportDetailResponse(
        import_record=_summary(result.result), transactions=[_transaction(item) for item in result.transactions],
        excluded_summary=_excluded_summary(result.excluded_summary),
        available_sheets=list(result.available_sheets),
        filtered_total=result.filtered_total if result.filtered_total is not None else result.total,
        operating_totals=_scope_totals(result.operating_totals),
        non_operating_totals=_scope_totals(result.non_operating_totals),
        yearly_trends=_period_trends(result.yearly_trends),
        monthly_trends=_period_trends(result.monthly_trends),
        category_breakdown=_category_breakdown(result.category_breakdown),
        date_outlier_years=list(result.date_outlier_years),
        date_outlier_count=result.date_outlier_count,
        page=result.page, page_size=result.page_size, total=result.total,
        dataset_version_id=result.dataset_version_id,
    )


@router.get("/imports/{import_id}/export.csv",
            responses={200: {"content": {"text/csv": {}}}, 403: {"model": ImportErrorResponse},
                       404: {"model": ImportErrorResponse}, 503: {"model": ImportErrorResponse}})
def export_import_csv(
    import_id: UUID,
    q: str | None = Query(default=None, max_length=120),
    direction: Direction | None = Query(default=None),
    sheet: str | None = Query(default=None, max_length=120),
    sort: SortOrder = Query(default="date_desc"),
    scope: CashFlowScope = Query(default="all"),
    category: str | None = Query(default=None, max_length=120),
    user: AuthenticatedUser = Depends(get_current_user),
    service: ImportService = Depends(get_import_service),
) -> Response:
    try:
        file_name, rows = service.export_import_csv(
            UUID(user.id), import_id, q=q, direction=direction, sheet=sheet,
            sort=sort, scope=scope, category=category,
        )
    except ImportFailure as error:
        return _failure(error)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["date", "description", "direction", "amount", "category",
                     "scope", "value_source", "sheet", "row"])
    for item in rows:
        writer.writerow([
            item.transaction_date.isoformat(),
            _safe_csv_cell(item.description),
            item.direction,
            f"{item.amount:.2f}",
            _safe_csv_cell(item.category),
            item.cash_flow_scope,
            item.value_source,
            _safe_csv_cell(item.source_sheet),
            item.source_row,
        ])
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", re.sub(r"\.xlsx$", "", file_name, flags=re.IGNORECASE))[:80] or "import"
    return PlainTextResponse(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{stem}-ledger.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/imports/{import_id}/reparse", response_model=ImportSummaryResponse,
             responses={403: {"model": ImportErrorResponse}, 404: {"model": ImportErrorResponse},
                        409: {"model": ImportErrorResponse},
                        422: {"model": ImportErrorResponse, "description": "Invalid Workbook"},
                        503: {"model": ImportErrorResponse}})
def reparse_import(
    import_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    service: ImportService = Depends(get_import_service),
) -> ImportSummaryResponse | JSONResponse:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Sign in to re-parse this workbook.")
    try:
        result = service.reparse_import(UUID(user.id), credentials.credentials, import_id)
    except ImportFailure as error:
        return _failure(error)
    return _summary(result)

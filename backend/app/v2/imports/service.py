"""Import orchestration and restricted Postgres/Storage adapters."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from decimal import Decimal
from typing import Protocol, cast
from urllib.parse import quote
from uuid import UUID, uuid4

import httpx
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.v2.imports.classification import classify_cash_flow_scope, matches_cash_flow_scope
from app.v2.imports.models import (
    CashFlowScope, Direction, ExcludedSummaryItem, ImportDetail, ImportFailure, ImportPage,
    ImportResult, ImportStatus, ParsedWorkbook, ParseError, PeriodTrendItem, ScopeTotals,
    SortOrder, TransactionRecord,
)
from app.v2.imports.parser import MAX_COMPRESSED_BYTES, classify_transaction_formula, parse_workbook

PARSER_VERSION = "c3"
STORAGE_BUCKET = "mill-workbooks"
SORT_CLAUSES: dict[SortOrder, str] = {
    "date_desc": "t.transaction_date desc, t.id desc",
    "date_asc": "t.transaction_date asc, t.id asc",
    "amount_desc": "t.amount desc, t.id desc",
    "amount_asc": "t.amount asc, t.id asc",
}


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class StorageGateway(Protocol):
    def upload(self, path: str, content: bytes, access_token: str) -> None:
        """Store exactly these bytes under a new private path or raise ImportFailure."""


class ImportRepository(Protocol):
    def reserve(self, user_id: UUID, file_name: str, file_hash: str, file_size: int,
                upload: Callable[[str], None]) -> tuple[ImportResult, bool]:
        """Reserve by hash; retry a failed import in place for its original uploader."""

    def mark_failed(self, user_id: UUID, import_id: UUID, code: str, message: str) -> None:
        """Mark only this user's staged import failed."""

    def commit(self, user_id: UUID, import_id: UUID, workbook: ParsedWorkbook) -> ImportResult:
        """Atomically insert one committed version and all source/transaction rows."""

    def list(self, user_id: UUID, page: int, page_size: int) -> ImportPage:
        """Return only the derived workspace's imports."""

    def detail(self, user_id: UUID, import_id: UUID, page: int, page_size: int,
               focus_transaction_id: UUID | None = None,
               q: str | None = None, direction: Direction | None = None,
               sheet: str | None = None, sort: SortOrder = "date_desc",
               scope: CashFlowScope = "all") -> ImportDetail:
        """Return a scoped import and one filtered transaction page or raise 404."""


class SupabaseStorageGateway:
    def __init__(self, url: str, publishable_key: str) -> None:
        if not url or not publishable_key:
            raise ImportFailure("storage_unconfigured", "Workbook storage is not configured.", 503, True)
        self._url = url.rstrip("/")
        self._publishable_key = publishable_key

    def upload(self, path: str, content: bytes, access_token: str) -> None:
        endpoint = f"{self._url}/storage/v1/object/{STORAGE_BUCKET}/{quote(path, safe='/')}"
        try:
            response = httpx.post(
                endpoint,
                content=content,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "apikey": self._publishable_key,
                    "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                },
                timeout=45.0,
            )
        except httpx.HTTPError as error:
            raise ImportFailure("storage_unavailable", "Workbook storage is unavailable. Please retry.",
                                503, True) from error
        if response.status_code in (401, 403):
            raise ImportFailure("storage_denied", "Your session cannot upload this workbook.", 403)
        if response.status_code == 413:
            raise ImportFailure("file_size", "The workbook exceeds the Storage size limit.", 413)
        if response.status_code not in (200, 201):
            raise ImportFailure("storage_unavailable", "Workbook storage rejected the upload. Please retry.",
                                503, True)


class PostgresImportRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @contextmanager
    def _session(self, user_id: UUID) -> Iterator[Session]:
        with Session(self._engine) as session, session.begin():
            session.execute(text("select set_config('request.jwt.claim.sub', :subject, true)"),
                            {"subject": str(user_id)})
            yield session

    @staticmethod
    def _workspace_id(session: Session, user_id: UUID) -> UUID:
        rows = session.execute(text("""
            select workspace_id from public.workspace_members
            where user_id = :user_id order by workspace_id limit 2
        """), {"user_id": user_id}).scalars().all()
        if not rows:
            raise ImportFailure("workspace_denied", "No mill workspace is assigned to your account.", 403)
        if len(rows) != 1:
            raise ImportFailure("workspace_ambiguous", "This account has more than one workspace.", 409)
        return cast(UUID, rows[0])

    @staticmethod
    def _summary(session: Session, workspace_id: UUID, import_id: UUID) -> ImportResult:
        row = session.execute(text("""
            select i.id, i.file_name, i.status, i.created_at, i.error_code, i.error_message,
              (select count(*) from public.source_rows s join public.dataset_versions v
                on v.id = s.dataset_version_id where v.import_id = i.id) as source_row_count,
              (select count(*) from public.transactions t join public.dataset_versions v
                on v.id = t.dataset_version_id where v.import_id = i.id) as transaction_count,
              (select coalesce(sum(t.amount), 0) from public.transactions t
                join public.dataset_versions v on v.id = t.dataset_version_id
                where v.import_id = i.id and t.direction = 'income') as income_total,
              (select coalesce(sum(t.amount), 0) from public.transactions t
                join public.dataset_versions v on v.id = t.dataset_version_id
                where v.import_id = i.id and t.direction = 'expense') as expense_total
            from public.imports i where i.id = :import_id and i.workspace_id = :workspace_id
        """), {"import_id": import_id, "workspace_id": workspace_id}).mappings().first()
        if row is None:
            raise ImportFailure("import_not_found", "Import not found.", 404)
        return ImportResult(
            id=row["id"], file_name=row["file_name"], status=cast(ImportStatus, row["status"]),
            source_row_count=row["source_row_count"], transaction_count=row["transaction_count"],
            income_total=Decimal(row["income_total"]), expense_total=Decimal(row["expense_total"]),
            created_at=row["created_at"], error_code=row["error_code"], error_message=row["error_message"],
        )

    def reserve(self, user_id: UUID, file_name: str, file_hash: str, file_size: int,
                upload: Callable[[str], None]) -> tuple[ImportResult, bool]:
        with self._session(user_id) as session:
            workspace_id = self._workspace_id(session, user_id)
            import_id = uuid4()
            storage_path = f"{workspace_id}/{import_id}.xlsx"
            inserted = session.execute(text("""
                insert into public.imports
                  (id, workspace_id, uploaded_by, file_name, file_hash, file_size,
                   storage_path, parser_version, status)
                values (:id, :workspace_id, :user_id, :file_name, :file_hash, :file_size,
                        :storage_path, :parser_version, 'staged')
                on conflict (workspace_id, file_hash) do nothing returning id
            """), {
                "id": import_id, "workspace_id": workspace_id, "user_id": user_id,
                "file_name": file_name, "file_hash": file_hash, "file_size": file_size,
                "storage_path": storage_path, "parser_version": PARSER_VERSION,
            }).scalar_one_or_none()
            if inserted is None:
                existing = session.execute(text("""
                    select id, status, uploaded_by from public.imports
                    where workspace_id = :workspace_id and file_hash = :file_hash
                """), {"workspace_id": workspace_id, "file_hash": file_hash}).mappings().one()
                existing_id = cast(UUID, existing["id"])
                if existing["status"] == "failed" and existing["uploaded_by"] == user_id:
                    retried = session.execute(text("""
                        update public.imports set status = 'staged', error_code = null,
                          error_message = null, parser_version = :parser_version
                        where id = :import_id and workspace_id = :workspace_id and status = 'failed'
                          and uploaded_by = :user_id returning id
                    """), {"import_id": existing_id, "workspace_id": workspace_id,
                           "user_id": user_id, "parser_version": PARSER_VERSION}).scalar_one_or_none()
                    if retried is not None:
                        return self._summary(session, workspace_id, existing_id), False
                return self._summary(session, workspace_id, existing_id), True
            # A rejected upload rolls this reservation back, allowing an identical retry.
            upload(storage_path)
            return self._summary(session, workspace_id, import_id), False

    def mark_failed(self, user_id: UUID, import_id: UUID, code: str, message: str) -> None:
        with self._session(user_id) as session:
            workspace_id = self._workspace_id(session, user_id)
            updated = session.execute(text("""
                update public.imports set status = 'failed', error_code = :code, error_message = :message
                where id = :import_id and workspace_id = :workspace_id
                  and uploaded_by = :user_id and status = 'staged'
                returning id
            """), {"import_id": import_id, "workspace_id": workspace_id, "user_id": user_id,
                   "code": code, "message": message}).scalar_one_or_none()
            if updated is None:
                raise ImportFailure("import_state", "Import is no longer staged.", 409)

    def commit(self, user_id: UUID, import_id: UUID, workbook: ParsedWorkbook) -> ImportResult:
        if not workbook.rows:
            raise ImportFailure("no_transactions", "No transactions are available to commit.", 422)
        with self._session(user_id) as session:
            workspace_id = self._workspace_id(session, user_id)
            row = session.execute(text("""
                select id, status from public.imports
                where id = :import_id and workspace_id = :workspace_id and uploaded_by = :user_id
                for update
            """), {"import_id": import_id, "workspace_id": workspace_id, "user_id": user_id}).mappings().first()
            if row is None or row["status"] != "staged":
                raise ImportFailure("import_state", "Import is no longer staged.", 409)

            version_id = uuid4()
            session.execute(text("""
                insert into public.dataset_versions
                  (id, workspace_id, import_id, version_number, status, created_by, committed_at)
                values (:id, :workspace_id, :import_id, 1, 'committed', :user_id, now())
            """), {"id": version_id, "workspace_id": workspace_id,
                   "import_id": import_id, "user_id": user_id})

            source_params: list[dict[str, object]] = []
            transaction_params: list[dict[str, object]] = []
            for item in workbook.rows:
                source_id = uuid4()
                source_params.append({
                    "id": source_id, "version_id": version_id, "sheet_name": item.sheet_name,
                    "row_number": item.row_number, "raw_cells": json.dumps(item.raw_cells, ensure_ascii=False),
                    "parse_status": "included", "reason": None,
                })
                transaction_params.append({
                    "id": uuid4(), "workspace_id": workspace_id, "version_id": version_id,
                    "source_id": source_id, "transaction_date": item.transaction_date,
                    "description": item.description, "direction": item.direction,
                    "amount": item.amount, "category": item.category,
                })
            for excluded in workbook.excluded_rows:
                source_params.append({
                    "id": uuid4(), "version_id": version_id, "sheet_name": excluded.sheet_name,
                    "row_number": excluded.row_number, "raw_cells": json.dumps(excluded.raw_cells, ensure_ascii=False),
                    "parse_status": "excluded", "reason": excluded.reason,
                })
            source_sql = text("""
                insert into public.source_rows
                  (id, dataset_version_id, sheet_name, row_number, raw_cells, parse_status, exclusion_reason)
                values (:id, :version_id, :sheet_name, :row_number, cast(:raw_cells as jsonb),
                        :parse_status, :reason)
            """)
            transaction_sql = text("""
                insert into public.transactions
                  (id, workspace_id, dataset_version_id, source_row_id, transaction_date,
                   description, direction, amount, category)
                values (:id, :workspace_id, :version_id, :source_id, :transaction_date,
                        :description, :direction, :amount, :category)
            """)
            for start in range(0, len(source_params), 500):
                session.execute(source_sql, source_params[start:start + 500])
            for start in range(0, len(transaction_params), 500):
                session.execute(transaction_sql, transaction_params[start:start + 500])
            session.execute(text("""
                update public.imports set status = 'committed'
                where id = :import_id and workspace_id = :workspace_id and status = 'staged'
            """), {"import_id": import_id, "workspace_id": workspace_id})
            return self._summary(session, workspace_id, import_id)

    def list(self, user_id: UUID, page: int, page_size: int) -> ImportPage:
        with self._session(user_id) as session:
            workspace_id = self._workspace_id(session, user_id)
            total = session.execute(text("""
                select count(*) from public.imports where workspace_id = :workspace_id
            """), {"workspace_id": workspace_id}).scalar_one()
            ids = session.execute(text("""
                select id from public.imports where workspace_id = :workspace_id
                order by created_at desc, id desc limit :limit offset :offset
            """), {"workspace_id": workspace_id, "limit": page_size,
                   "offset": (page - 1) * page_size}).scalars().all()
            return ImportPage(tuple(self._summary(session, workspace_id, item) for item in ids),
                              page, page_size, total)

    def detail(self, user_id: UUID, import_id: UUID, page: int, page_size: int,
               focus_transaction_id: UUID | None = None,
               q: str | None = None, direction: Direction | None = None,
               sheet: str | None = None, sort: SortOrder = "date_desc",
               scope: CashFlowScope = "all") -> ImportDetail:
        order_sql = SORT_CLAUSES.get(sort, SORT_CLAUSES["date_desc"])
        where_parts = ["v.import_id = :import_id", "t.workspace_id = :workspace_id"]
        with self._session(user_id) as session:
            workspace_id = self._workspace_id(session, user_id)
            params: dict[str, object] = {"import_id": import_id, "workspace_id": workspace_id}
            query_text = (q or "").strip()
            if query_text:
                where_parts.append(r"t.description ilike :q_pattern escape '\'")
                params["q_pattern"] = f"%{_escape_like(query_text)}%"
            if direction is not None:
                where_parts.append("t.direction = :direction")
                params["direction"] = direction
            sheet_name = (sheet or "").strip()
            if sheet_name:
                where_parts.append("s.sheet_name = :sheet_name")
                params["sheet_name"] = sheet_name
            where_sql = " and ".join(where_parts)
            summary = self._summary(session, workspace_id, import_id)
            version_id = session.execute(text("""
                select id from public.dataset_versions where import_id = :import_id
                  and workspace_id = :workspace_id and status = 'committed'
                order by version_number desc limit 1
            """), {"import_id": import_id, "workspace_id": workspace_id}).scalar_one_or_none()
            available_sheets: tuple[str, ...] = ()
            operating_totals = ScopeTotals(Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), 0)
            non_operating_totals = ScopeTotals(Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), 0)
            yearly_trends: tuple[PeriodTrendItem, ...] = ()
            monthly_trends: tuple[PeriodTrendItem, ...] = ()
            if version_id is not None:
                sheet_rows = session.execute(text("""
                    select distinct s.sheet_name
                    from public.transactions t
                    join public.source_rows s on s.id = t.source_row_id
                    where t.dataset_version_id = :version_id and t.workspace_id = :workspace_id
                    order by s.sheet_name
                """), {"version_id": version_id, "workspace_id": workspace_id}).scalars().all()
                available_sheets = tuple(sheet_rows)
                all_meta = session.execute(text("""
                    select t.transaction_date, t.direction, t.amount, t.description
                    from public.transactions t
                    where t.dataset_version_id = :version_id and t.workspace_id = :workspace_id
                """), {"version_id": version_id, "workspace_id": workspace_id}).mappings().all()
                op_inc = op_exp = non_inc = non_exp = Decimal("0.00")
                op_cnt = non_cnt = 0
                year_acc: dict[str, list[Decimal | int]] = {}
                month_acc: dict[str, list[Decimal | int]] = {}
                for mrow in all_meta:
                    amt = Decimal(mrow["amount"])
                    row_scope = classify_cash_flow_scope(mrow["description"])
                    is_inc = mrow["direction"] == "income"
                    yk = f"{mrow['transaction_date'].year:04d}"
                    mk = f"{mrow['transaction_date'].year:04d}-{mrow['transaction_date'].month:02d}"
                    yb = year_acc.setdefault(yk, [Decimal("0.00"), Decimal("0.00"), 0, Decimal("0.00"), Decimal("0.00")])
                    mb = month_acc.setdefault(mk, [Decimal("0.00"), Decimal("0.00"), 0, Decimal("0.00"), Decimal("0.00")])
                    yb[2] = int(yb[2]) + 1
                    mb[2] = int(mb[2]) + 1
                    if is_inc:
                        yb[0] = Decimal(yb[0]) + amt
                        mb[0] = Decimal(mb[0]) + amt
                    else:
                        yb[1] = Decimal(yb[1]) + amt
                        mb[1] = Decimal(mb[1]) + amt
                    if row_scope == "operating":
                        op_cnt += 1
                        if is_inc:
                            op_inc += amt
                            yb[3] = Decimal(yb[3]) + amt
                            mb[3] = Decimal(mb[3]) + amt
                        else:
                            op_exp += amt
                            yb[4] = Decimal(yb[4]) + amt
                            mb[4] = Decimal(mb[4]) + amt
                    else:
                        non_cnt += 1
                        if is_inc:
                            non_inc += amt
                        else:
                            non_exp += amt
                operating_totals = ScopeTotals(op_inc, op_exp, op_inc - op_exp, op_cnt)
                non_operating_totals = ScopeTotals(non_inc, non_exp, non_inc - non_exp, non_cnt)
                yearly_trends = tuple(
                    PeriodTrendItem(
                        period=k,
                        income=Decimal(v[0]),
                        expense=Decimal(v[1]),
                        net=Decimal(v[0]) - Decimal(v[1]),
                        transaction_count=int(v[2]),
                        operating_income=Decimal(v[3]),
                        operating_expense=Decimal(v[4]),
                        operating_net=Decimal(v[3]) - Decimal(v[4]),
                    )
                    for k, v in sorted(year_acc.items())
                )
                monthly_trends = tuple(
                    PeriodTrendItem(
                        period=k,
                        income=Decimal(v[0]),
                        expense=Decimal(v[1]),
                        net=Decimal(v[0]) - Decimal(v[1]),
                        transaction_count=int(v[2]),
                        operating_income=Decimal(v[3]),
                        operating_expense=Decimal(v[4]),
                        operating_net=Decimal(v[3]) - Decimal(v[4]),
                    )
                    for k, v in sorted(month_acc.items())[-36:]
                )
            if scope == "all":
                filtered_total = int(session.execute(text(f"""
                    select count(*) from public.transactions t
                    join public.source_rows s on s.id = t.source_row_id
                    join public.dataset_versions v on v.id = t.dataset_version_id
                    where {where_sql}
                """), params).scalar_one())
                if focus_transaction_id is not None:
                    offset = session.execute(text(f"""
                        select position from (
                          select t.id, row_number() over (order by {order_sql}) - 1 as position
                          from public.transactions t
                          join public.source_rows s on s.id = t.source_row_id
                          join public.dataset_versions v on v.id = t.dataset_version_id
                          where {where_sql}
                        ) ranked where id = :focus_id
                    """), {**params, "focus_id": focus_transaction_id}).scalar_one_or_none()
                    if offset is None:
                        raise ImportFailure("transaction_not_found", "Source transaction not found in this import.", 404)
                    page = int(offset) // page_size + 1
                rows = session.execute(text(f"""
                    select t.id, s.sheet_name, s.row_number, s.raw_cells, t.transaction_date, t.description,
                           t.direction, t.amount, t.category
                    from public.transactions t
                    join public.source_rows s on s.id = t.source_row_id
                    join public.dataset_versions v on v.id = t.dataset_version_id
                    where {where_sql}
                    order by {order_sql} limit :limit offset :offset
                """), {**params, "limit": page_size, "offset": (page - 1) * page_size}).mappings().all()
            else:
                ordered_candidates = session.execute(text(f"""
                    select t.id, t.description
                    from public.transactions t
                    join public.source_rows s on s.id = t.source_row_id
                    join public.dataset_versions v on v.id = t.dataset_version_id
                    where {where_sql}
                    order by {order_sql}
                """), params).mappings().all()
                matched_ids = [item["id"] for item in ordered_candidates
                               if matches_cash_flow_scope(item["description"], scope)]
                filtered_total = len(matched_ids)
                if focus_transaction_id is not None:
                    try:
                        pos = matched_ids.index(focus_transaction_id)
                    except ValueError as error:
                        raise ImportFailure("transaction_not_found",
                                            "Source transaction not found in this import.", 404) from error
                    page = pos // page_size + 1
                start_idx = (page - 1) * page_size
                page_ids = matched_ids[start_idx:start_idx + page_size]
                if page_ids:
                    fetched = session.execute(text("""
                        select t.id, s.sheet_name, s.row_number, s.raw_cells, t.transaction_date, t.description,
                               t.direction, t.amount, t.category
                        from public.transactions t
                        join public.source_rows s on s.id = t.source_row_id
                        where t.workspace_id = :workspace_id and t.id = any(cast(:ids as uuid[]))
                    """), {"workspace_id": workspace_id, "ids": [str(item) for item in page_ids]}).mappings().all()
                    by_id = {item["id"]: item for item in fetched}
                    rows = [by_id[item_id] for item_id in page_ids if item_id in by_id]
                else:
                    rows = []
            transactions = tuple(TransactionRecord(
                id=row["id"], source_sheet=row["sheet_name"], source_row=row["row_number"],
                transaction_date=row["transaction_date"], description=row["description"],
                direction=cast(Direction, row["direction"]), amount=Decimal(row["amount"]),
                category=row["category"],
                value_source=classify_transaction_formula(
                    row["raw_cells"] if isinstance(row["raw_cells"], dict) else {},
                    Decimal(row["amount"]),
                ),
                cash_flow_scope=classify_cash_flow_scope(row["description"]),
            ) for row in rows)
            excluded_summary: tuple[ExcludedSummaryItem, ...] = ()
            if version_id is not None:
                grouped = session.execute(text("""
                    select sheet_name, coalesce(exclusion_reason, 'unknown') as reason, count(*)::int as count
                    from public.source_rows
                    where dataset_version_id = :version_id and parse_status = 'excluded'
                    group by sheet_name, coalesce(exclusion_reason, 'unknown')
                    order by count(*) desc, sheet_name, reason
                """), {"version_id": version_id}).mappings().all()
                excluded_summary = tuple(
                    ExcludedSummaryItem(sheet_name=item["sheet_name"], reason=item["reason"], count=item["count"])
                    for item in grouped
                )
            return ImportDetail(summary, transactions, page, page_size, summary.transaction_count,
                                version_id, excluded_summary, available_sheets, filtered_total,
                                operating_totals, non_operating_totals, yearly_trends, monthly_trends)


class ImportService:
    def __init__(self, repository: ImportRepository, storage: StorageGateway) -> None:
        self._repository = repository
        self._storage = storage

    def create_import(self, user_id: UUID, access_token: str, file_name: str, content: bytes,
                      proposed_hash: str | None = None) -> tuple[ImportResult, bool]:
        """Store and parse once per hash, retrying the uploader's failed row in place."""
        safe_name = file_name.replace("\\", "/").rsplit("/", 1)[-1]
        if not safe_name.lower().endswith(".xlsx") or not 1 <= len(safe_name) <= 255:
            raise ImportFailure("unsupported_file", "Choose an .xlsx workbook.", 422)
        if not content or len(content) > MAX_COMPRESSED_BYTES:
            raise ImportFailure("file_size", "The workbook must be between 1 byte and 10 MB.", 413)
        file_hash = hashlib.sha256(content).hexdigest()
        if proposed_hash is not None and proposed_hash.lower() != file_hash:
            raise ImportFailure("hash_mismatch", "The workbook hash did not match its contents.", 422)
        try:
            result, duplicate = self._repository.reserve(
                user_id, safe_name, file_hash, len(content),
                lambda path: self._storage.upload(path, content, access_token),
            )
        except SQLAlchemyError as error:
            raise ImportFailure("database_unavailable", "The import database is unavailable. Please retry.",
                                503, True) from error
        if duplicate:
            return result, True
        try:
            parsed = parse_workbook(content)
        except ParseError as error:
            try:
                self._repository.mark_failed(user_id, result.id, error.code, error.message)
            except SQLAlchemyError as database_error:
                raise ImportFailure("database_unavailable", "The import failed but its status could not be saved.",
                                    503, True, result.id) from database_error
            raise ImportFailure(error.code, error.message, 422, import_id=result.id) from error
        try:
            return self._repository.commit(user_id, result.id, parsed), False
        except SQLAlchemyError as error:
            try:
                self._repository.mark_failed(user_id, result.id, "commit_failed", "The ledger commit failed.")
            except (SQLAlchemyError, ImportFailure):
                pass  # The staged row remains visible for investigation; never expose a partial ledger.
            raise ImportFailure("database_unavailable", "The ledger commit failed. No transactions were saved.",
                                503, import_id=result.id) from error

    def list_imports(self, user_id: UUID, page: int, page_size: int) -> ImportPage:
        """Read one page of imports for the user's sole workspace."""
        try:
            return self._repository.list(user_id, page, page_size)
        except SQLAlchemyError as error:
            raise ImportFailure("database_unavailable", "The import database is unavailable.", 503, True) from error

    def get_import(self, user_id: UUID, import_id: UUID, page: int, page_size: int,
                   focus_transaction_id: UUID | None = None,
                   q: str | None = None, direction: Direction | None = None,
                   sheet: str | None = None, sort: SortOrder = "date_desc",
                   scope: CashFlowScope = "all") -> ImportDetail:
        """Read one import and one filtered transaction page, hiding foreign IDs as 404."""
        try:
            if (focus_transaction_id is None and q is None and direction is None
                    and sheet is None and sort == "date_desc" and scope == "all"):
                return self._repository.detail(user_id, import_id, page, page_size)
            return self._repository.detail(user_id, import_id, page, page_size, focus_transaction_id,
                                           q=q, direction=direction, sheet=sheet, sort=sort, scope=scope)
        except SQLAlchemyError as error:
            raise ImportFailure("database_unavailable", "The import database is unavailable.", 503, True) from error

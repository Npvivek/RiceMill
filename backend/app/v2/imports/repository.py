"""Restricted Postgres repository for workspace-scoped workbook imports."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from decimal import Decimal
from typing import Protocol, cast
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.v2.imports.analytics import compute_summary_rollup
from app.v2.imports.classification import classify_cash_flow_scope, matches_cash_flow_scope
from app.v2.imports.models import (
    CashFlowScope, CategorySummaryItem, Direction, ExcludedSummaryItem, ImportDetail, ImportFailure,
    ImportPage, ImportResult, ImportStatus, ParsedWorkbook, PeriodTrendItem, ScopeTotals,
    SortOrder, TransactionRecord,
)
from app.v2.imports.parser import classify_transaction_formula

PARSER_VERSION = "c3"
MAX_EXPORT_ROWS = 25_000
SORT_CLAUSES: dict[SortOrder, str] = {
    "date_desc": "t.transaction_date desc, t.id desc",
    "date_asc": "t.transaction_date asc, t.id asc",
    "amount_desc": "t.amount desc, t.id desc",
    "amount_asc": "t.amount asc, t.id asc",
}


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class ImportRepository(Protocol):
    def reserve(self, user_id: UUID, file_name: str, file_hash: str, file_size: int,
                upload: Callable[[str], None]) -> tuple[ImportResult, bool]:
        """Reserve by hash; retry a failed import in place for its original uploader."""

    def mark_failed(self, user_id: UUID, import_id: UUID, code: str, message: str) -> None:
        """Mark only this user's staged import failed."""

    def commit(self, user_id: UUID, import_id: UUID, workbook: ParsedWorkbook) -> ImportResult:
        """Atomically insert one committed version and all source/transaction rows."""

    def reparse_target(self, user_id: UUID, import_id: UUID) -> str:
        """Return storage_path for a committed import uploaded by user_id or raise 403/404/409."""

    def append_version(self, user_id: UUID, import_id: UUID, workbook: ParsedWorkbook) -> ImportResult:
        """Atomically append a new committed dataset_version (version_number + 1) without mutating history."""

    def list(self, user_id: UUID, page: int, page_size: int) -> ImportPage:
        """Return only the derived workspace's imports."""

    def detail(self, user_id: UUID, import_id: UUID, page: int, page_size: int,
               focus_transaction_id: UUID | None = None,
               q: str | None = None, direction: Direction | None = None,
               sheet: str | None = None, sort: SortOrder = "date_desc",
               scope: CashFlowScope = "all",
               category: str | None = None,
               include_summary: bool = True) -> ImportDetail:
        """Return a scoped import and one filtered transaction page or raise 404."""

    def export_rows(self, user_id: UUID, import_id: UUID, *,
                    q: str | None = None, direction: Direction | None = None,
                    sheet: str | None = None, sort: SortOrder = "date_desc",
                    scope: CashFlowScope = "all",
                    category: str | None = None) -> tuple[str, tuple[TransactionRecord, ...]]:
        """Return (file_name, filtered transactions) capped at MAX_EXPORT_ROWS."""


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
            with latest as (
              select id from public.dataset_versions
              where import_id = :import_id and workspace_id = :workspace_id and status = 'committed'
              order by version_number desc limit 1
            )
            select i.id, i.file_name, i.status, i.created_at, i.error_code, i.error_message,
              coalesce((select count(*) from public.source_rows s
                where s.dataset_version_id = (select id from latest)), 0) as source_row_count,
              coalesce((select count(*) from public.transactions t
                where t.dataset_version_id = (select id from latest)), 0) as transaction_count,
              coalesce((select sum(t.amount) from public.transactions t
                where t.dataset_version_id = (select id from latest) and t.direction = 'income'), 0) as income_total,
              coalesce((select sum(t.amount) from public.transactions t
                where t.dataset_version_id = (select id from latest) and t.direction = 'expense'), 0) as expense_total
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

    @staticmethod
    def _insert_version_rows(
        session: Session, workspace_id: UUID, import_id: UUID, version_number: int,
        parent_version_id: UUID | None, user_id: UUID, workbook: ParsedWorkbook,
    ) -> UUID:
        version_id = uuid4()
        session.execute(text("""
            insert into public.dataset_versions
              (id, workspace_id, import_id, parent_version_id, version_number, status, created_by, committed_at)
            values (:id, :workspace_id, :import_id, :parent_version_id, :version_number, 'committed', :user_id, now())
        """), {"id": version_id, "workspace_id": workspace_id, "import_id": import_id,
               "parent_version_id": parent_version_id, "version_number": version_number, "user_id": user_id})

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
        return version_id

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
            self._insert_version_rows(session, workspace_id, import_id, 1, None, user_id, workbook)
            session.execute(text("""
                update public.imports set status = 'committed'
                where id = :import_id and workspace_id = :workspace_id and status = 'staged'
            """), {"import_id": import_id, "workspace_id": workspace_id})
            return self._summary(session, workspace_id, import_id)

    def reparse_target(self, user_id: UUID, import_id: UUID) -> str:
        with self._session(user_id) as session:
            workspace_id = self._workspace_id(session, user_id)
            row = session.execute(text("""
                select storage_path, status, uploaded_by from public.imports
                where id = :import_id and workspace_id = :workspace_id
            """), {"import_id": import_id, "workspace_id": workspace_id}).mappings().first()
            if row is None:
                raise ImportFailure("import_not_found", "Import not found.", 404)
            if row["uploaded_by"] != user_id:
                raise ImportFailure("reparse_denied", "Only the original uploader can re-parse this workbook.", 403)
            if row["status"] != "committed":
                raise ImportFailure("import_state", "Only committed imports can be re-parsed.", 409)
            return str(row["storage_path"])

    def append_version(self, user_id: UUID, import_id: UUID, workbook: ParsedWorkbook) -> ImportResult:
        if not workbook.rows:
            raise ImportFailure("no_transactions", "No transactions are available to commit.", 422)
        with self._session(user_id) as session:
            workspace_id = self._workspace_id(session, user_id)
            row = session.execute(text("""
                select id, status, uploaded_by from public.imports
                where id = :import_id and workspace_id = :workspace_id
                for update
            """), {"import_id": import_id, "workspace_id": workspace_id}).mappings().first()
            if row is None:
                raise ImportFailure("import_not_found", "Import not found.", 404)
            if row["uploaded_by"] != user_id:
                raise ImportFailure("reparse_denied", "Only the original uploader can re-parse this workbook.", 403)
            if row["status"] != "committed":
                raise ImportFailure("import_state", "Only committed imports can be re-parsed.", 409)
            latest = session.execute(text("""
                select id, version_number from public.dataset_versions
                where import_id = :import_id and workspace_id = :workspace_id
                order by version_number desc limit 1
            """), {"import_id": import_id, "workspace_id": workspace_id}).mappings().first()
            next_number = int(latest["version_number"]) + 1 if latest is not None else 1
            parent_id = cast(UUID | None, latest["id"] if latest is not None else None)
            self._insert_version_rows(session, workspace_id, import_id, next_number, parent_id, user_id, workbook)
            session.execute(text("""
                update public.imports set parser_version = :parser_version
                where id = :import_id and workspace_id = :workspace_id and uploaded_by = :user_id
            """), {"parser_version": PARSER_VERSION, "import_id": import_id,
                   "workspace_id": workspace_id, "user_id": user_id})
            return self._summary(session, workspace_id, import_id)

    def list(self, user_id: UUID, page: int, page_size: int) -> ImportPage:
        with self._session(user_id) as session:
            workspace_id = self._workspace_id(session, user_id)
            total = int(session.execute(text("""
                select count(*) from public.imports where workspace_id = :workspace_id
            """), {"workspace_id": workspace_id}).scalar_one())
            rows = session.execute(text("""
                select i.id, i.file_name, i.status, i.created_at, i.error_code, i.error_message,
                  coalesce(sr.source_row_count, 0) as source_row_count,
                  coalesce(tx.transaction_count, 0) as transaction_count,
                  coalesce(tx.income_total, 0) as income_total,
                  coalesce(tx.expense_total, 0) as expense_total
                from public.imports i
                left join lateral (
                  select v.id
                  from public.dataset_versions v
                  where v.import_id = i.id
                    and v.workspace_id = :workspace_id
                    and v.status = 'committed'
                  order by v.version_number desc
                  limit 1
                ) lv on true
                left join lateral (
                  select count(*)::int as source_row_count
                  from public.source_rows s
                  where s.dataset_version_id = lv.id
                ) sr on lv.id is not null
                left join lateral (
                  select
                    count(*)::int as transaction_count,
                    coalesce(sum(t.amount) filter (where t.direction = 'income'), 0) as income_total,
                    coalesce(sum(t.amount) filter (where t.direction = 'expense'), 0) as expense_total
                  from public.transactions t
                  where t.dataset_version_id = lv.id
                ) tx on lv.id is not null
                where i.workspace_id = :workspace_id
                order by i.created_at desc, i.id desc
                limit :limit offset :offset
            """), {"workspace_id": workspace_id, "limit": page_size,
                   "offset": (page - 1) * page_size}).mappings().all()
            items = tuple(
                ImportResult(
                    id=row["id"],
                    file_name=row["file_name"],
                    status=cast(ImportStatus, row["status"]),
                    source_row_count=int(row["source_row_count"]),
                    transaction_count=int(row["transaction_count"]),
                    income_total=Decimal(row["income_total"]),
                    expense_total=Decimal(row["expense_total"]),
                    created_at=row["created_at"],
                    error_code=row["error_code"],
                    error_message=row["error_message"],
                )
                for row in rows
            )
            return ImportPage(items, page, page_size, total)

    @staticmethod
    def _build_filters(version_id: UUID, workspace_id: UUID, q: str | None,
                       direction: Direction | None, sheet: str | None,
                       category: str | None) -> tuple[str, dict[str, object]]:
        where_parts = ["t.dataset_version_id = :version_id", "t.workspace_id = :workspace_id"]
        params: dict[str, object] = {"version_id": version_id, "workspace_id": workspace_id}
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
        category_name = (category or "").strip()
        if category_name:
            where_parts.append("t.category = :category")
            params["category"] = category_name
        return " and ".join(where_parts), params

    @staticmethod
    def _row_to_record(row: object) -> TransactionRecord:
        mapping = cast(dict[str, object], row)
        raw_cells = mapping["raw_cells"]
        amount = Decimal(str(mapping["amount"]))
        description = str(mapping["description"])
        return TransactionRecord(
            id=cast(UUID, mapping["id"]),
            source_sheet=str(mapping["sheet_name"]),
            source_row=cast(int, mapping["row_number"]),
            transaction_date=mapping["transaction_date"],  # type: ignore[arg-type]
            description=description,
            direction=cast(Direction, mapping["direction"]),
            amount=amount,
            category=str(mapping["category"]),
            value_source=classify_transaction_formula(raw_cells if isinstance(raw_cells, dict) else {}, amount),
            cash_flow_scope=classify_cash_flow_scope(description),
        )

    def detail(self, user_id: UUID, import_id: UUID, page: int, page_size: int,
               focus_transaction_id: UUID | None = None,
               q: str | None = None, direction: Direction | None = None,
               sheet: str | None = None, sort: SortOrder = "date_desc",
               scope: CashFlowScope = "all",
               category: str | None = None,
               include_summary: bool = True) -> ImportDetail:
        order_sql = SORT_CLAUSES.get(sort, SORT_CLAUSES["date_desc"])
        with self._session(user_id) as session:
            workspace_id = self._workspace_id(session, user_id)
            summary = self._summary(session, workspace_id, import_id)
            version_id = session.execute(text("""
                select id from public.dataset_versions where import_id = :import_id
                  and workspace_id = :workspace_id and status = 'committed'
                order by version_number desc limit 1
            """), {"import_id": import_id, "workspace_id": workspace_id}).scalar_one_or_none()
            where_sql, params = (
                self._build_filters(version_id, workspace_id, q, direction, sheet, category)
                if version_id is not None else ("1 = 0", {})
            )
            available_sheets: tuple[str, ...] = ()
            operating_totals: ScopeTotals | None = None
            non_operating_totals: ScopeTotals | None = None
            yearly_trends: tuple[PeriodTrendItem, ...] = ()
            monthly_trends: tuple[PeriodTrendItem, ...] = ()
            category_breakdown: tuple[CategorySummaryItem, ...] = ()
            date_outlier_years: tuple[int, ...] = ()
            date_outlier_count = 0
            if include_summary:
                operating_totals = ScopeTotals(Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), 0)
                non_operating_totals = ScopeTotals(Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), 0)
            if include_summary and version_id is not None:
                sheet_rows = session.execute(text("""
                    select distinct s.sheet_name
                    from public.transactions t
                    join public.source_rows s on s.id = t.source_row_id
                    where t.dataset_version_id = :version_id and t.workspace_id = :workspace_id
                    order by s.sheet_name
                """), {"version_id": version_id, "workspace_id": workspace_id}).scalars().all()
                available_sheets = tuple(sheet_rows)
                all_meta = session.execute(text("""
                    select t.transaction_date, t.direction, t.amount, t.description, t.category
                    from public.transactions t
                    where t.dataset_version_id = :version_id and t.workspace_id = :workspace_id
                """), {"version_id": version_id, "workspace_id": workspace_id}).mappings().all()
                rollup = compute_summary_rollup(all_meta)
                operating_totals = rollup.operating_totals
                non_operating_totals = rollup.non_operating_totals
                yearly_trends = rollup.yearly_trends
                monthly_trends = rollup.monthly_trends
                category_breakdown = rollup.category_breakdown
                date_outlier_years = rollup.date_outlier_years
                date_outlier_count = rollup.date_outlier_count

            if scope == "all":
                filtered_total = int(session.execute(text(f"""
                    select count(*) from public.transactions t
                    join public.source_rows s on s.id = t.source_row_id
                    where {where_sql}
                """), params).scalar_one())
                if focus_transaction_id is not None:
                    offset = session.execute(text(f"""
                        select position from (
                          select t.id, row_number() over (order by {order_sql}) - 1 as position
                          from public.transactions t
                          join public.source_rows s on s.id = t.source_row_id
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
                    where {where_sql}
                    order by {order_sql} limit :limit offset :offset
                """), {**params, "limit": page_size, "offset": (page - 1) * page_size}).mappings().all()
            else:
                ordered_candidates = session.execute(text(f"""
                    select t.id, t.description
                    from public.transactions t
                    join public.source_rows s on s.id = t.source_row_id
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
            transactions = tuple(self._row_to_record(row) for row in rows)
            excluded_summary: tuple[ExcludedSummaryItem, ...] = ()
            if include_summary and version_id is not None:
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
                                operating_totals, non_operating_totals, yearly_trends, monthly_trends,
                                category_breakdown, date_outlier_years, date_outlier_count)

    def export_rows(self, user_id: UUID, import_id: UUID, *,
                    q: str | None = None, direction: Direction | None = None,
                    sheet: str | None = None, sort: SortOrder = "date_desc",
                    scope: CashFlowScope = "all",
                    category: str | None = None) -> tuple[str, tuple[TransactionRecord, ...]]:
        order_sql = SORT_CLAUSES.get(sort, SORT_CLAUSES["date_desc"])
        with self._session(user_id) as session:
            workspace_id = self._workspace_id(session, user_id)
            summary = self._summary(session, workspace_id, import_id)
            version_id = session.execute(text("""
                select id from public.dataset_versions where import_id = :import_id
                  and workspace_id = :workspace_id and status = 'committed'
                order by version_number desc limit 1
            """), {"import_id": import_id, "workspace_id": workspace_id}).scalar_one_or_none()
            if version_id is None:
                return summary.file_name, ()
            where_sql, params = self._build_filters(version_id, workspace_id, q, direction, sheet, category)
            if scope == "all":
                rows = session.execute(text(f"""
                    select t.id, s.sheet_name, s.row_number, s.raw_cells, t.transaction_date, t.description,
                           t.direction, t.amount, t.category
                    from public.transactions t
                    join public.source_rows s on s.id = t.source_row_id
                    where {where_sql}
                    order by {order_sql}
                    limit :max_rows
                """), {**params, "max_rows": MAX_EXPORT_ROWS}).mappings().all()
            else:
                ordered_candidates = session.execute(text(f"""
                    select t.id, t.description
                    from public.transactions t
                    join public.source_rows s on s.id = t.source_row_id
                    where {where_sql}
                    order by {order_sql}
                """), params).mappings().all()
                selected_ids = [
                    item["id"] for item in ordered_candidates
                    if matches_cash_flow_scope(item["description"], scope)
                ][:MAX_EXPORT_ROWS]
                if not selected_ids:
                    return summary.file_name, ()
                fetched = session.execute(text("""
                    select t.id, s.sheet_name, s.row_number, s.raw_cells, t.transaction_date, t.description,
                           t.direction, t.amount, t.category
                    from public.transactions t
                    join public.source_rows s on s.id = t.source_row_id
                    where t.workspace_id = :workspace_id and t.id = any(cast(:ids as uuid[]))
                """), {"workspace_id": workspace_id, "ids": [str(item) for item in selected_ids]}).mappings().all()
                by_id = {item["id"]: item for item in fetched}
                rows = [by_id[item_id] for item_id in selected_ids if item_id in by_id]
            return summary.file_name, tuple(self._row_to_record(row) for row in rows)

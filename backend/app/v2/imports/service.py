"""Import orchestration service (re-exports repository and storage adapters)."""

from __future__ import annotations

import hashlib
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.v2.imports.models import (
    CashFlowScope, Direction, ImportDetail, ImportFailure, ImportPage, ImportResult,
    ParseError, SortOrder, TransactionRecord,
)
from app.v2.imports.parser import MAX_COMPRESSED_BYTES, parse_workbook
from app.v2.imports.repository import (
    MAX_EXPORT_ROWS, PARSER_VERSION, SORT_CLAUSES, ImportRepository, PostgresImportRepository,
)
from app.v2.imports.storage import STORAGE_BUCKET, StorageGateway, SupabaseStorageGateway

__all__ = [
    "MAX_EXPORT_ROWS",
    "PARSER_VERSION",
    "SORT_CLAUSES",
    "STORAGE_BUCKET",
    "ImportRepository",
    "ImportService",
    "PostgresImportRepository",
    "StorageGateway",
    "SupabaseStorageGateway",
]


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
                   scope: CashFlowScope = "all",
                   category: str | None = None,
                   include_summary: bool = True) -> ImportDetail:
        """Read one import and one filtered transaction page, hiding foreign IDs as 404."""
        try:
            if (focus_transaction_id is None and q is None and direction is None
                    and sheet is None and sort == "date_desc" and scope == "all"
                    and category is None and include_summary):
                return self._repository.detail(user_id, import_id, page, page_size)
            return self._repository.detail(user_id, import_id, page, page_size, focus_transaction_id,
                                           q=q, direction=direction, sheet=sheet, sort=sort, scope=scope,
                                           category=category, include_summary=include_summary)
        except SQLAlchemyError as error:
            raise ImportFailure("database_unavailable", "The import database is unavailable.", 503, True) from error

    def export_import_csv(self, user_id: UUID, import_id: UUID, *,
                          q: str | None = None, direction: Direction | None = None,
                          sheet: str | None = None, sort: SortOrder = "date_desc",
                          scope: CashFlowScope = "all",
                          category: str | None = None) -> tuple[str, tuple[TransactionRecord, ...]]:
        """Read filtered transactions for CSV export, enforcing workspace RLS."""
        try:
            return self._repository.export_rows(
                user_id, import_id, q=q, direction=direction, sheet=sheet,
                sort=sort, scope=scope, category=category,
            )
        except SQLAlchemyError as error:
            raise ImportFailure("database_unavailable", "The import database is unavailable.", 503, True) from error

    def reparse_import(self, user_id: UUID, access_token: str, import_id: UUID) -> ImportResult:
        """Re-parse a committed import's stored workbook into a new dataset_version."""
        try:
            storage_path = self._repository.reparse_target(user_id, import_id)
        except SQLAlchemyError as error:
            raise ImportFailure("database_unavailable", "The import database is unavailable.", 503, True) from error
        content = self._storage.download(storage_path, access_token)
        try:
            parsed = parse_workbook(content)
        except ParseError as error:
            raise ImportFailure(error.code, error.message, 422, import_id=import_id) from error
        try:
            return self._repository.append_version(user_id, import_id, parsed)
        except SQLAlchemyError as error:
            raise ImportFailure("database_unavailable", "Re-parse failed; the previous version is unchanged.",
                                503, True, import_id=import_id) from error

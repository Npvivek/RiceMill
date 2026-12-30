"""Private Supabase Storage gateway for uploaded workbooks."""

from __future__ import annotations

from typing import Protocol
from urllib.parse import quote

import httpx

from app.v2.imports.models import ImportFailure
from app.v2.imports.parser import MAX_COMPRESSED_BYTES

STORAGE_BUCKET = "mill-workbooks"


class StorageGateway(Protocol):
    def upload(self, path: str, content: bytes, access_token: str) -> None:
        """Store exactly these bytes under a new private path or raise ImportFailure."""

    def download(self, path: str, access_token: str) -> bytes:
        """Read stored workbook bytes using the caller's JWT or raise ImportFailure."""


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

    def download(self, path: str, access_token: str) -> bytes:
        endpoint = f"{self._url}/storage/v1/object/{STORAGE_BUCKET}/{quote(path, safe='/')}"
        try:
            response = httpx.get(
                endpoint,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "apikey": self._publishable_key,
                },
                timeout=45.0,
            )
        except httpx.HTTPError as error:
            raise ImportFailure("storage_unavailable", "Workbook storage is unavailable. Please retry.",
                                503, True) from error
        if response.status_code in (401, 403):
            raise ImportFailure("storage_denied", "Your session cannot read this stored workbook.", 403)
        if response.status_code == 404:
            raise ImportFailure("workbook_missing", "The original workbook file is no longer in storage.", 404)
        if response.status_code != 200:
            raise ImportFailure("storage_unavailable", "Workbook storage failed to download the file.", 503, True)
        if not response.content or len(response.content) > MAX_COMPRESSED_BYTES:
            raise ImportFailure("file_size", "The stored workbook exceeds the 10 MB limit.", 413)
        return response.content

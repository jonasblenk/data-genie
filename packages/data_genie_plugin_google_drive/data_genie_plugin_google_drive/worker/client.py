from __future__ import annotations

from datetime import UTC, datetime, timedelta
from io import BytesIO
from threading import Lock
from typing import Any
from urllib.parse import urlencode

import jwt
from pypdf import PdfReader
from app.config import get_settings

from app.connectors.common import (
    ConnectorRequestContext,
    RequestOutcome,
    RequestPolicy,
    decode_json_response,
    normalize_optional_string,
    read_error_response_detail,
    resolve_string_config,
)
from data_genie_plugin_google_drive.worker.oauth import (
    GOOGLE_DRIVE_REFRESH_TOKEN_CREDENTIAL_KIND,
    GoogleDriveAccessTokenManager,
    GoogleDriveOAuthTokenBundle,
    refresh_google_drive_access_token,
)
from app.repository import ConnectorRecord

from data_genie_plugin_google_drive.worker.constants import (
    GOOGLE_DRIVE_FILE_SIZE_FIELDS,
    GOOGLE_DRIVE_QUERY_MODE_NO_INLINE,
    GOOGLE_DRIVE_QUERY_MODE_SIMPLIFIED,
    logger,
)
from data_genie_plugin_google_drive.worker.path_resolver import GoogleDrivePathResolver
from data_genie_plugin_google_drive.worker.queries import (
    build_google_drive_start_page_token_query,
    infer_google_drive_query_mode,
    query_uses_google_drive_inline_permissions,
    should_retry_google_drive_invalid_value_query,
    simplify_google_drive_invalid_value_query,
    strip_google_drive_inline_permissions_query,
    summarize_google_drive_query_for_log,
)
from data_genie_plugin_google_drive.worker.spreadsheet import (
    build_google_sheet_range,
    extract_google_sheet_title_from_range,
    google_sheet_sort_key,
    render_google_sheet_xlsx_export,
)
from data_genie_plugin_google_drive.shared.credentials import (
    decode_service_account_secret,
    require_service_account_field,
)


class GoogleDriveClient:
    def __init__(self, runtime: ConnectorRequestContext) -> None:
        self.runtime = runtime
        self._path_resolver = GoogleDrivePathResolver(runtime)

    def request_google_drive_page_with_inline_permissions_fallback(
        self,
        *,
        url: str,
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
        query: dict[str, object],
        operation_name: str,
    ) -> tuple[RequestOutcome, str]:
        attempted_queries = [("initial", query)]
        resolved_query_mode = infer_google_drive_query_mode(query)
        outcome = self._request_with_access_token_manager(
            access_token_manager=access_token_manager,
            method="GET",
            url=url,
            headers={"Accept": "application/json"},
            query=query,
            request_policy=request_policy,
        )
        if not should_retry_google_drive_invalid_value_query(outcome.response):
            return outcome, resolved_query_mode

        fallback_candidates: list[tuple[str, dict[str, object]]] = []
        if query_uses_google_drive_inline_permissions(query):
            fallback_candidates.append(
                (GOOGLE_DRIVE_QUERY_MODE_NO_INLINE, strip_google_drive_inline_permissions_query(query))
            )
        simplified_query = simplify_google_drive_invalid_value_query(
            fallback_candidates[-1][1] if fallback_candidates else query
        )
        if simplified_query != (fallback_candidates[-1][1] if fallback_candidates else query):
            fallback_candidates.append((GOOGLE_DRIVE_QUERY_MODE_SIMPLIFIED, simplified_query))

        for fallback_kind, fallback_query in fallback_candidates:
            logger.warning(
                "google_drive_invalid_value_query_retry operation=%s url=%s retry_kind=%s detail=%s query=%s",
                operation_name,
                url,
                fallback_kind,
                read_error_response_detail(outcome.response) or "none",
                summarize_google_drive_query_for_log(fallback_query),
            )
            attempted_queries.append((fallback_kind, fallback_query))
            outcome = self._request_with_access_token_manager(
                access_token_manager=access_token_manager,
                method="GET",
                url=url,
                headers={"Accept": "application/json"},
                query=fallback_query,
                request_policy=request_policy,
            )
            if not should_retry_google_drive_invalid_value_query(outcome.response):
                return outcome, fallback_kind

        logger.error(
            "google_drive_invalid_value_query_failed operation=%s url=%s attempts=%s final_detail=%s",
            operation_name,
            url,
            [
                {
                    "kind": attempt_kind,
                    "query": summarize_google_drive_query_for_log(attempt_query),
                }
                for attempt_kind, attempt_query in attempted_queries
            ],
            read_error_response_detail(outcome.response) or "none",
        )
        return outcome, resolved_query_mode

    def fetch_text_content(
        self,
        *,
        file_id: str,
        mime_type: str | None,
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
    ) -> tuple[str, RequestOutcome | None]:
        if not mime_type:
            return "", None
        if mime_type == "application/vnd.google-apps.document":
            outcome = self._request_with_access_token_manager(
                access_token_manager=access_token_manager,
                method="GET",
                url=f"https://www.googleapis.com/drive/v3/files/{file_id}/export",
                headers={},
                query={"mimeType": "text/plain"},
                request_policy=request_policy,
            )
            if outcome.response.status_code >= 400:
                return "", outcome
            return outcome.response.body.decode("utf-8", errors="ignore").strip(), outcome
        if mime_type == "application/vnd.google-apps.spreadsheet":
            return self.fetch_spreadsheet_text_content(
                file_id=file_id,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
            )
        if mime_type == "application/pdf":
            outcome = self._request_with_access_token_manager(
                access_token_manager=access_token_manager,
                method="GET",
                url=f"https://www.googleapis.com/drive/v3/files/{file_id}",
                headers={},
                query={"alt": "media"},
                request_policy=request_policy,
            )
            if outcome.response.status_code >= 400:
                return "", outcome
            return extract_pdf_text(outcome.response.body), outcome
        if mime_type.startswith("text/") or mime_type in {
            "application/json",
            "application/xml",
            "application/yaml",
            "text/markdown",
        }:
            outcome = self._request_with_access_token_manager(
                access_token_manager=access_token_manager,
                method="GET",
                url=f"https://www.googleapis.com/drive/v3/files/{file_id}",
                headers={},
                query={"alt": "media"},
                request_policy=request_policy,
            )
            if outcome.response.status_code >= 400:
                return "", outcome
            return outcome.response.body.decode("utf-8", errors="ignore").strip(), outcome
        return "", None

    def fetch_spreadsheet_text_content(
        self,
        *,
        file_id: str,
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
    ) -> tuple[str, RequestOutcome | None]:
        metadata_outcome = self._request_with_access_token_manager(
            access_token_manager=access_token_manager,
            method="GET",
            url=f"https://sheets.googleapis.com/v4/spreadsheets/{file_id}",
            headers={"Accept": "application/json"},
            query={"fields": "sheets.properties(title,index)"},
            request_policy=request_policy,
        )
        if metadata_outcome.response.status_code >= 400:
            return self.fetch_spreadsheet_export_text_content(
                file_id=file_id,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
            )

        payload = decode_json_response(metadata_outcome.response)
        sheets = payload.get("sheets") or []
        if not isinstance(sheets, list):
            return self.fetch_spreadsheet_export_text_content(
                file_id=file_id,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
            )

        sheet_titles: list[str] = []
        for sheet in sorted(sheets, key=google_sheet_sort_key):
            if not isinstance(sheet, dict):
                continue
            properties = sheet.get("properties")
            if not isinstance(properties, dict):
                continue
            title = normalize_optional_string(properties.get("title"))
            if title:
                sheet_titles.append(title)
        if not sheet_titles:
            return self.fetch_spreadsheet_export_text_content(
                file_id=file_id,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
            )

        values_outcome = self._request_with_access_token_manager(
            access_token_manager=access_token_manager,
            method="GET",
            url=f"https://sheets.googleapis.com/v4/spreadsheets/{file_id}/values:batchGet",
            headers={"Accept": "application/json"},
            query={
                "majorDimension": "ROWS",
                "ranges": tuple(build_google_sheet_range(title) for title in sheet_titles),
            },
            request_policy=request_policy,
        )
        if values_outcome.response.status_code >= 400:
            return self.fetch_spreadsheet_export_text_content(
                file_id=file_id,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
            )

        values_payload = decode_json_response(values_outcome.response)
        value_ranges = values_payload.get("valueRanges") or []
        if not isinstance(value_ranges, list):
            return self.fetch_spreadsheet_export_text_content(
                file_id=file_id,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
            )

        rendered_sheets: list[str] = []
        for value_range in value_ranges:
            if not isinstance(value_range, dict):
                continue
            range_name = normalize_optional_string(value_range.get("range"))
            title = extract_google_sheet_title_from_range(range_name) or "Sheet"
            rows = value_range.get("values") or []
            if not isinstance(rows, list):
                continue

            rendered_rows: list[str] = []
            for row in rows:
                if not isinstance(row, list):
                    continue
                cells = [str(cell).strip() for cell in row]
                if not any(cells):
                    continue
                rendered_rows.append(" | ".join(cells))

            if rendered_rows:
                rendered_sheets.append("\n".join([f"Sheet: {title}", *rendered_rows]))

        if not rendered_sheets:
            return self.fetch_spreadsheet_export_text_content(
                file_id=file_id,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
            )
        return "\n\n".join(rendered_sheets).strip(), values_outcome

    def fetch_spreadsheet_export_text_content(
        self,
        *,
        file_id: str,
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
    ) -> tuple[str, RequestOutcome | None]:
        export_outcome = self._request_with_access_token_manager(
            access_token_manager=access_token_manager,
            method="GET",
            url=f"https://www.googleapis.com/drive/v3/files/{file_id}/export",
            headers={},
            query={"mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
            request_policy=request_policy,
        )
        if export_outcome.response.status_code >= 400:
            return "", export_outcome
        return render_google_sheet_xlsx_export(export_outcome.response.body), export_outcome

    def fetch_permission_principals_for_target(
        self,
        *,
        target_id: str,
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
        allow_missing: bool = False,
    ) -> tuple[list[str], RequestOutcome | None, str]:
        outcome = self._request_with_access_token_manager(
            access_token_manager=access_token_manager,
            method="GET",
            url=f"https://www.googleapis.com/drive/v3/files/{target_id}/permissions",
            headers={"Accept": "application/json"},
            query={
                "supportsAllDrives": "true",
                "fields": (
                    "permissions(type,emailAddress,domain,role,deleted,"
                    "permissionDetails(inherited,inheritedFrom,permissionType,role))"
                ),
            },
            request_policy=request_policy,
        )
        response = outcome.response
        if allow_missing and response.status_code == 404:
            return [], outcome, "known"
        if response.status_code >= 400:
            return [], outcome, "unknown"
        payload = decode_json_response(response)
        permission_principals, permissions_known = extract_google_drive_permission_principals(payload.get("permissions"))
        if not permissions_known:
            return [], outcome, "unknown"
        return permission_principals, outcome, "known"

    def resolve_permission_principals(
        self,
        *,
        file_id: str,
        fallback_target_ids: list[str],
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
        inline_permissions: Any | None = None,
        permission_cache: dict[str, tuple[tuple[str, ...], str]] | None = None,
        permission_cache_lock: Lock | None = None,
    ) -> tuple[list[str], tuple[RequestOutcome, ...], str]:
        outcomes: list[RequestOutcome] = []

        inline_principal_ids, inline_permissions_known = extract_google_drive_permission_principals(inline_permissions)
        if inline_permissions_known:
            principal_ids = inline_principal_ids
            acl_status = "known"
        else:
            principal_ids, outcome, acl_status = self.fetch_permission_principals_for_target(
                target_id=file_id,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
            )
            if outcome is not None:
                outcomes.append(outcome)
        if acl_status != "known" or principal_ids:
            return principal_ids, tuple(outcomes), acl_status

        seen_target_ids = {file_id}
        for target_id in fallback_target_ids:
            normalized_target_id = target_id.strip()
            if not normalized_target_id or normalized_target_id in seen_target_ids:
                continue
            seen_target_ids.add(normalized_target_id)
            cached_principals, cached_acl_status = self._read_cached_permission_principals(
                target_id=normalized_target_id,
                permission_cache=permission_cache,
                permission_cache_lock=permission_cache_lock,
            )
            if cached_acl_status is not None:
                if cached_acl_status != "known":
                    return [], tuple(outcomes), cached_acl_status
                if cached_principals:
                    return cached_principals, tuple(outcomes), "known"
                continue
            inherited_principals, inherited_outcome, inherited_acl_status = self.fetch_permission_principals_for_target(
                target_id=normalized_target_id,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
                allow_missing=True,
            )
            if inherited_outcome is not None:
                outcomes.append(inherited_outcome)
            self._write_cached_permission_principals(
                target_id=normalized_target_id,
                principal_ids=inherited_principals,
                acl_status=inherited_acl_status,
                permission_cache=permission_cache,
                permission_cache_lock=permission_cache_lock,
            )
            if inherited_acl_status != "known":
                return [], tuple(outcomes), inherited_acl_status
            if inherited_principals:
                return inherited_principals, tuple(outcomes), "known"

        return [], tuple(outcomes), "known"

    def fetch_start_page_token(
        self,
        *,
        drive_id: str | None,
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
    ) -> tuple[str | None, RequestOutcome | None]:
        outcome = self._request_with_access_token_manager(
            access_token_manager=access_token_manager,
            method="GET",
            url="https://www.googleapis.com/drive/v3/changes/startPageToken",
            headers={"Accept": "application/json"},
            query=build_google_drive_start_page_token_query(drive_id=drive_id),
            request_policy=request_policy,
        )
        if outcome.response.status_code >= 400:
            return None, outcome
        payload = decode_json_response(outcome.response)
        return normalize_optional_string(payload.get("startPageToken")), outcome

    def resolve_google_drive_file_size_bytes(
        self,
        *,
        file_id: str,
        file_payload: dict[str, Any],
        mime_type: str | None,
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
        max_file_size_bytes: int | None,
    ) -> tuple[int | None, RequestOutcome | None]:
        if mime_type is not None and mime_type.startswith("application/vnd.google-apps."):
            return None, None

        file_size_bytes = read_google_drive_file_size_bytes(file_payload, mime_type=mime_type)
        if file_size_bytes is not None or max_file_size_bytes is None:
            return file_size_bytes, None

        outcome = self._request_with_access_token_manager(
            access_token_manager=access_token_manager,
            method="GET",
            url=f"https://www.googleapis.com/drive/v3/files/{file_id}",
            headers={"Accept": "application/json"},
            query={
                "supportsAllDrives": "true",
                "fields": f"id,mimeType,{GOOGLE_DRIVE_FILE_SIZE_FIELDS}",
            },
            request_policy=request_policy,
        )
        if outcome.response.status_code >= 400:
            return None, outcome
        payload = decode_json_response(outcome.response)
        resolved_mime_type = normalize_optional_string(payload.get("mimeType")) or mime_type
        return read_google_drive_file_size_bytes(payload, mime_type=resolved_mime_type), outcome

    def resolve_path(
        self,
        *,
        file_payload: dict[str, Any],
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
        folder_cache: dict[str, tuple[str, tuple[str, ...]]],
        drive_name_cache: dict[str, str | None],
        folder_cache_lock: Lock | None = None,
        drive_name_cache_lock: Lock | None = None,
    ) -> tuple[list[str], list[str], list[str], tuple[RequestOutcome, ...]]:
        return self._path_resolver.resolve_path(
            file_payload=file_payload,
            access_token_manager=access_token_manager,
            request_policy=request_policy,
            folder_cache=folder_cache,
            drive_name_cache=drive_name_cache,
            folder_cache_lock=folder_cache_lock,
            drive_name_cache_lock=drive_name_cache_lock,
        )

    def build_access_token_manager(
        self,
        *,
        connector: ConnectorRecord,
        request_policy: RequestPolicy,
    ) -> GoogleDriveAccessTokenManager:
        if connector.credential_auth_kind == GOOGLE_DRIVE_REFRESH_TOKEN_CREDENTIAL_KIND:
            refresh_token = connector.credential_value or connector.credential_env_ref or ""
            token_bundle = refresh_google_drive_access_token(
                settings=get_settings(),
                refresh_token=refresh_token,
            )
            persist_refresh_token = self.runtime.persist_connector_credential
            if (
                persist_refresh_token is not None
                and token_bundle.refresh_token
                and token_bundle.refresh_token != refresh_token
            ):
                persist_refresh_token(connector, token_bundle.refresh_token)
            return GoogleDriveAccessTokenManager(
                connector_id=str(connector.id),
                connector_name=connector.name,
                credential_auth_kind=connector.credential_auth_kind,
                current_access_token=token_bundle.access_token,
                current_access_token_expires_at=token_bundle.access_token_expires_at,
                current_refresh_token=token_bundle.refresh_token,
                persist_refresh_token=(
                    (lambda refresh_token: persist_refresh_token(connector, refresh_token))
                    if persist_refresh_token is not None
                    else None
                ),
                refresh_access_token_fn=lambda current_refresh_token: refresh_google_drive_access_token(
                    settings=get_settings(),
                    refresh_token=current_refresh_token or "",
                ),
            )
        if connector.credential_auth_kind != "service_account":
            return GoogleDriveAccessTokenManager(
                connector_id=str(connector.id),
                connector_name=connector.name,
                credential_auth_kind=connector.credential_auth_kind,
                current_access_token=self.runtime.resolve_access_token(connector),
            )

        service_account_payload = decode_service_account_secret(
            self.runtime.resolve_access_token(connector),
            invalid_json_message="Service account credentials must be stored as JSON.",
            invalid_type_message="Service account credentials must decode to a JSON object.",
            exception_factory=ValueError,
        )
        token_url = normalize_optional_string(service_account_payload.get("token_uri")) or "https://oauth2.googleapis.com/token"
        client_email = require_service_account_field(
            service_account_payload,
            "client_email",
            normalize_string=normalize_optional_string,
            missing_field_message="Service account credentials are missing required field {key!r}.",
            exception_factory=ValueError,
        )
        private_key = require_service_account_field(
            service_account_payload,
            "private_key",
            normalize_string=normalize_optional_string,
            missing_field_message="Service account credentials are missing required field {key!r}.",
            exception_factory=ValueError,
        )
        delegated_user_email = resolve_string_config(connector.config_json.get("delegated_user_email"))
        token_bundle = self._exchange_service_account_access_token(
            token_url=token_url,
            client_email=client_email,
            private_key=private_key,
            delegated_user_email=delegated_user_email,
            request_policy=request_policy,
        )
        return GoogleDriveAccessTokenManager(
            connector_id=str(connector.id),
            connector_name=connector.name,
            credential_auth_kind=connector.credential_auth_kind,
            current_access_token=token_bundle.access_token,
            current_access_token_expires_at=token_bundle.access_token_expires_at,
            refresh_access_token_fn=lambda _current_refresh_token: self._exchange_service_account_access_token(
                token_url=token_url,
                client_email=client_email,
                private_key=private_key,
                delegated_user_email=delegated_user_email,
                request_policy=request_policy,
            ),
        )

    def resolve_scope(
        self,
        *,
        configured_drive_id: str | None,
        folder_ids: list[str],
        cursor_state: dict[str, object] | None,
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
    ) -> tuple[str | None, str]:
        if configured_drive_id:
            return configured_drive_id, "shared_drive"
        if isinstance(cursor_state, dict):
            cursor_scope = normalize_optional_string(cursor_state.get("drive_scope"))
            cursor_drive_id = normalize_optional_string(cursor_state.get("drive_id"))
            if cursor_scope == "user_drive":
                return None, "user_drive"
            if cursor_drive_id:
                return cursor_drive_id, "shared_drive"
        for folder_id in folder_ids:
            folder_payload, _outcome = self._path_resolver.fetch_folder_metadata(
                folder_id=folder_id,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
                include_drive_id=True,
            )
            if folder_payload is None:
                continue
            folder_drive_id = normalize_optional_string(folder_payload.get("driveId"))
            if folder_drive_id:
                return folder_drive_id, "shared_drive"
        if folder_ids:
            return None, "user_drive"
        raise ValueError("Google Drive connectors need either a shared drive ID or at least one folder ID.")

    def _read_cached_permission_principals(
        self,
        *,
        target_id: str,
        permission_cache: dict[str, tuple[tuple[str, ...], str]] | None,
        permission_cache_lock: Lock | None,
    ) -> tuple[list[str], str | None]:
        if permission_cache is None:
            return [], None
        with (permission_cache_lock or _NullLock()):
            cached = permission_cache.get(target_id)
        if cached is None:
            return [], None
        cached_principals, cached_acl_status = cached
        return list(cached_principals), cached_acl_status

    def _write_cached_permission_principals(
        self,
        *,
        target_id: str,
        principal_ids: list[str],
        acl_status: str,
        permission_cache: dict[str, tuple[tuple[str, ...], str]] | None,
        permission_cache_lock: Lock | None,
    ) -> None:
        if permission_cache is None:
            return
        with (permission_cache_lock or _NullLock()):
            permission_cache[target_id] = (tuple(principal_ids), acl_status)

    def _request_with_access_token_manager(
        self,
        *,
        access_token_manager: GoogleDriveAccessTokenManager,
        method: str,
        url: str,
        headers: dict[str, str],
        query: dict[str, object] | None,
        request_policy: RequestPolicy,
        body: bytes | None = None,
    ) -> RequestOutcome:
        access_token = access_token_manager.get_access_token()
        outcome = self.runtime.request_with_retries(
            method=method,
            url=url,
            headers={
                **headers,
                "Authorization": f"Bearer {access_token}",
            },
            query=query,
            body=body,
            request_policy=request_policy,
        )
        if (
            outcome.response.status_code != 401
            or access_token_manager.refresh_access_token_fn is None
        ):
            return outcome

        refreshed_access_token = access_token_manager.refresh_access_token(
            previous_access_token=access_token,
        )
        retry_outcome = self.runtime.request_with_retries(
            method=method,
            url=url,
            headers={
                **headers,
                "Authorization": f"Bearer {refreshed_access_token}",
            },
            query=query,
            body=body,
            request_policy=request_policy,
        )
        return RequestOutcome(
            response=retry_outcome.response,
            retry_count=outcome.retry_count + retry_outcome.retry_count,
            rate_limit_retry_count=outcome.rate_limit_retry_count + retry_outcome.rate_limit_retry_count,
            backoff_seconds=outcome.backoff_seconds + retry_outcome.backoff_seconds,
        )

    def _exchange_service_account_access_token(
        self,
        *,
        token_url: str,
        client_email: str,
        private_key: str,
        delegated_user_email: str | None,
        request_policy: RequestPolicy,
    ) -> GoogleDriveOAuthTokenBundle:
        issued_at = int(datetime.now(tz=UTC).timestamp())
        claims: dict[str, object] = {
            "iss": client_email,
            "scope": " ".join(
                [
                    "https://www.googleapis.com/auth/drive.readonly",
                    "https://www.googleapis.com/auth/spreadsheets.readonly",
                ]
            ),
            "aud": token_url,
            "iat": issued_at,
            "exp": issued_at + 3600,
        }
        if delegated_user_email:
            claims["sub"] = delegated_user_email

        assertion = jwt.encode(claims, private_key, algorithm="RS256")
        outcome = self.runtime.request_with_retries(
            method="POST",
            url=token_url,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            query=None,
            body=urlencode(
                {
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                }
            ).encode("utf-8"),
            request_policy=request_policy,
        )
        payload = decode_json_response(outcome.response)
        access_token = normalize_optional_string(payload.get("access_token"))
        expires_in = payload.get("expires_in")
        if access_token is None:
            raise ValueError("Google service account token response did not include access_token.")
        if not isinstance(expires_in, int):
            raise ValueError("Google service account token response did not include expires_in.")
        return GoogleDriveOAuthTokenBundle(
            refresh_token="",
            access_token=access_token,
            access_token_expires_at=datetime.now(tz=UTC) + timedelta(seconds=max(expires_in, 0)),
        )


def extract_google_drive_permission_principals(permissions_payload: Any) -> tuple[list[str], bool]:
    if permissions_payload is None:
        return [], False
    if not isinstance(permissions_payload, list):
        return [], False

    principal_ids: list[str] = []
    for permission in permissions_payload:
        if not isinstance(permission, dict):
            continue
        if bool(permission.get("deleted")):
            continue
        permission_type = normalize_optional_string(permission.get("type"))
        if permission_type == "user":
            email = normalize_optional_string(permission.get("emailAddress"))
            if email:
                principal_ids.append(f"user:{email}")
        elif permission_type == "group":
            email = normalize_optional_string(permission.get("emailAddress"))
            if email:
                principal_ids.append(f"group:{email}")
        elif permission_type == "domain":
            domain = normalize_optional_string(permission.get("domain"))
            if domain:
                principal_ids.append(f"group:domain:{domain}")
        elif permission_type == "anyone":
            principal_ids.append("group:all")
    return principal_ids, True


def extract_pdf_text(content: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(content))
    except Exception as exc:
        raise ValueError("Invalid PDF document payload.") from exc

    pages: list[str] = []
    try:
        for page in reader.pages:
            extracted = page.extract_text() or ""
            normalized = extracted.strip()
            if normalized:
                pages.append(normalized)
    except Exception as exc:
        raise ValueError("Failed to extract PDF text content.") from exc

    return "\n\n".join(pages).strip()


def read_google_drive_file_size_bytes(file_payload: dict[str, Any], *, mime_type: str | None) -> int | None:
    if mime_type == "application/vnd.google-apps.folder":
        return None
    for key in ("size", "quotaBytesUsed"):
        value = file_payload.get(key)
        if isinstance(value, int) and value >= 0:
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
    return None


class _NullLock:
    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool:
        return False

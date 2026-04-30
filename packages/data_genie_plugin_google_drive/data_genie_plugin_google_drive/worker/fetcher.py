from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import TypedDict


from app.connectors.common import (
    ConnectorRequestContext,
    FetchBatchHandler,
    FetchProgressHandler,
    FetchResult,
    RequestMetrics,
    RequestOutcome,
    RequestPolicy,
    decode_json_response,
    max_cursor,
    normalize_optional_string,
    read_default_allowed_principal_ids,
    read_positive_int,
    resolve_string_config,
    read_string_list_config,
)
from data_genie_plugin_google_drive.worker.client import GoogleDriveClient
from data_genie_plugin_google_drive.worker.constants import (
    DEFAULT_GOOGLE_DRIVE_IGNORED_MIME_TYPE_PREFIXES,
    DEFAULT_GOOGLE_DRIVE_MAX_FILE_SIZE_BYTES,
    DEFAULT_GOOGLE_DRIVE_MAX_PARALLEL_FILE_REQUESTS,
    GOOGLE_DRIVE_QUERY_MODE_INLINE,
    MAX_LOG_SAMPLE_IDS,
    logger,
)
from data_genie_plugin_google_drive.worker.payload_builder import GoogleDrivePayloadBuilder
from data_genie_plugin_google_drive.worker.queries import (
    apply_google_drive_query_mode,
    build_google_drive_change_cursor_state,
    build_google_drive_changes_query,
    build_google_drive_files_query,
    build_google_drive_folder_children_query,
    determine_google_drive_recovery_reason,
    read_cursor_state_token,
    read_google_drive_change_token,
)
from app.repository import ConnectorRecord


_GOOGLE_DRIVE_QUERY_MODE_ORDER = {
    "inline_permissions": 0,
    "without_inline_permissions": 1,
    "simplified_query": 2,
}


class GoogleDriveListingPage(TypedDict):
    folder_id: str | None
    page_token: str | None
    payload: dict[str, object]
    outcome: RequestOutcome
    listing_query_mode: str


class GoogleDriveListingBatch(TypedDict):
    pages: list[GoogleDriveListingPage]
    listing_query_mode: str


class GoogleDriveConnectorFetcher:
    def __init__(self, runtime: ConnectorRequestContext) -> None:
        self.runtime = runtime
        self._client = GoogleDriveClient(runtime)
        self._payload_builder = GoogleDrivePayloadBuilder(self._client)

    def fetch(
        self,
        connector: ConnectorRecord,
        *,
        cursor_token: str | None,
        cursor_state: dict[str, object] | None,
        batch_handler: FetchBatchHandler | None = None,
        progress_handler: FetchProgressHandler | None = None,
    ) -> FetchResult:
        default_principals = read_default_allowed_principal_ids(connector)
        configured_drive_id = resolve_string_config(connector.config_json.get("drive_id"))
        folder_ids = read_string_list_config(connector.config_json.get("folder_ids"))
        ignored_mime_type_prefixes = tuple(
            read_string_list_config(connector.config_json.get("ignored_mime_type_prefixes"))
            or DEFAULT_GOOGLE_DRIVE_IGNORED_MIME_TYPE_PREFIXES
        )
        page_size = read_positive_int(connector.config_json.get("page_size"), default=50)
        max_parallel_file_requests = read_positive_int(
            connector.config_json.get("max_parallel_file_requests"),
            default=DEFAULT_GOOGLE_DRIVE_MAX_PARALLEL_FILE_REQUESTS,
        )
        max_file_size_bytes = resolve_google_drive_max_file_size_bytes(connector.config_json)
        request_policy = self.runtime.build_request_policy(connector)
        access_token_manager = self._client.build_access_token_manager(
            connector=connector,
            request_policy=request_policy,
        )
        drive_id, drive_scope = self._client.resolve_scope(
            configured_drive_id=configured_drive_id,
            folder_ids=folder_ids,
            cursor_state=cursor_state,
            access_token_manager=access_token_manager,
            request_policy=request_policy,
        )
        recovery_reason = None
        if cursor_token is None:
            recovery_reason = determine_google_drive_recovery_reason(
                cursor_state=cursor_state,
                configured_drive_id=configured_drive_id,
                resolved_drive_id=drive_id,
                drive_scope=drive_scope,
                folder_ids=folder_ids,
            )
        logger.info(
            "google_drive_fetch_started connector_id=%s connector_name=%s drive_scope=%s drive_id=%s folder_count=%s manual_cursor=%s recovery_reason=%s page_size=%s timeout_seconds=%s max_retries=%s max_parallel_file_requests=%s max_file_size_bytes=%s",
            connector.id,
            connector.name,
            drive_scope,
            drive_id or "none",
            len(folder_ids),
            cursor_token is not None,
            recovery_reason or "none",
            page_size,
            request_policy.timeout_seconds,
            request_policy.max_retries,
            max_parallel_file_requests,
            max_file_size_bytes or "none",
        )
        if recovery_reason is not None:
            return self._fetch_listing(
                access_token_manager=access_token_manager,
                drive_id=drive_id,
                drive_scope=drive_scope,
                folder_ids=folder_ids,
                page_size=page_size,
                request_policy=request_policy,
                default_principals=default_principals,
                ignored_mime_type_prefixes=ignored_mime_type_prefixes,
                modified_time_after=None,
                recovery_reason=recovery_reason,
                max_parallel_file_requests=max_parallel_file_requests,
                max_file_size_bytes=max_file_size_bytes,
                batch_handler=batch_handler,
                progress_handler=progress_handler,
            )

        if read_google_drive_change_token(cursor_state):
            return self._fetch_changes(
                access_token_manager=access_token_manager,
                drive_id=drive_id,
                drive_scope=drive_scope,
                folder_ids=folder_ids,
                page_size=page_size,
                request_policy=request_policy,
                default_principals=default_principals,
                ignored_mime_type_prefixes=ignored_mime_type_prefixes,
                cursor_state=cursor_state,
                max_parallel_file_requests=max_parallel_file_requests,
                max_file_size_bytes=max_file_size_bytes,
                batch_handler=batch_handler,
                progress_handler=progress_handler,
            )

        modified_time_after = read_cursor_state_token(
            connector_type="google_drive",
            cursor_key="modified_time_after",
            cursor_token=cursor_token,
            cursor_state=cursor_state,
        )
        return self._fetch_listing(
            access_token_manager=access_token_manager,
            drive_id=drive_id,
            drive_scope=drive_scope,
            folder_ids=folder_ids,
            page_size=page_size,
            request_policy=request_policy,
            default_principals=default_principals,
            ignored_mime_type_prefixes=ignored_mime_type_prefixes,
            modified_time_after=modified_time_after,
            max_parallel_file_requests=max_parallel_file_requests,
            max_file_size_bytes=max_file_size_bytes,
            batch_handler=batch_handler,
            progress_handler=progress_handler,
        )

    def _fetch_listing(
        self,
        *,
        access_token_manager,
        drive_id: str | None,
        drive_scope: str,
        folder_ids: list[str],
        page_size: int,
        request_policy: RequestPolicy,
        default_principals: list[str],
        ignored_mime_type_prefixes: tuple[str, ...],
        modified_time_after: str | None,
        recovery_reason: str | None = None,
        max_parallel_file_requests: int = DEFAULT_GOOGLE_DRIVE_MAX_PARALLEL_FILE_REQUESTS,
        max_file_size_bytes: int | None = None,
        batch_handler: FetchBatchHandler | None = None,
        progress_handler: FetchProgressHandler | None = None,
    ) -> FetchResult:
        query_clauses = ["trashed = false"]
        if modified_time_after:
            query_clauses.append(f"modifiedTime >= '{modified_time_after}'")

        next_cursor = modified_time_after
        is_incremental = modified_time_after is not None
        normalized_payloads: list[dict[str, object]] = []
        raw_documents: dict[str, dict[str, object]] = {}
        accepted_document_count = 0
        exported_text_count = 0
        page_count = 0
        page_token: str | None = None
        request_metrics = RequestMetrics()
        folder_cache: dict[str, tuple[str, tuple[str, ...]]] = {}
        drive_name_cache: dict[str, str | None] = {}
        permission_cache: dict[str, tuple[tuple[str, ...], str]] = {}
        out_of_scope_count = 0
        ambiguous_scope_count = 0
        ambiguous_acl_count = 0
        acl_hidden_count = 0
        text_export_error_count = 0
        ignored_mime_count = 0
        skipped_large_file_count = 0
        removed_external_ids: set[str] = set()
        seen_file_ids: set[str] = set()
        ambiguous_scope_file_ids: list[str] = []
        ambiguous_acl_file_ids: list[str] = []
        out_of_scope_file_ids: list[str] = []
        text_export_error_file_ids: list[str] = []
        ignored_mime_file_ids: list[str] = []
        skipped_large_file_ids: list[str] = []
        use_folder_scoped_user_drive_listing = drive_scope == "user_drive" and bool(folder_ids)
        pending_folder_states = [{"folder_id": folder_id, "page_token": None} for folder_id in dict.fromkeys(folder_ids)]
        traversed_folder_ids: set[str] = set()
        listing_query_mode = GOOGLE_DRIVE_QUERY_MODE_INLINE

        while True:
            if progress_handler is not None:
                progress_handler(
                    {
                        "phase": "fetching",
                        "message": f"Fetching Google Drive page {page_count + 1}",
                        "page_count": page_count,
                        "accepted_document_count": accepted_document_count,
                    }
                )
            active_listing_states: list[dict[str, str | None]]
            if use_folder_scoped_user_drive_listing:
                filtered_pending_folder_states: list[dict[str, str | None]] = []
                for folder_state in pending_folder_states:
                    folder_id = normalize_optional_string(folder_state.get("folder_id"))
                    current_folder_page_token = normalize_optional_string(folder_state.get("page_token"))
                    if folder_id is None:
                        continue
                    if current_folder_page_token is None and folder_id in traversed_folder_ids:
                        continue
                    filtered_pending_folder_states.append(
                        {"folder_id": folder_id, "page_token": current_folder_page_token}
                    )
                pending_folder_states = filtered_pending_folder_states
                if not pending_folder_states:
                    break

                active_listing_states = pending_folder_states[: max(1, max_parallel_file_requests)]
                pending_folder_states = pending_folder_states[len(active_listing_states) :]
                for active_listing_state in active_listing_states:
                    active_folder_id = normalize_optional_string(active_listing_state.get("folder_id"))
                    active_page_token = normalize_optional_string(active_listing_state.get("page_token"))
                    if active_folder_id is not None and active_page_token is None:
                        traversed_folder_ids.add(active_folder_id)
            else:
                active_listing_states = [{"folder_id": None, "page_token": page_token}]

            listing_batch = self._request_listing_pages(
                access_token_manager=access_token_manager,
                request_policy=request_policy,
                drive_id=drive_id,
                query=" and ".join(query_clauses),
                page_size=page_size,
                drive_scope=drive_scope,
                is_incremental=is_incremental,
                accepted_document_count=accepted_document_count,
                listing_states=active_listing_states,
                listing_query_mode=listing_query_mode,
                max_parallel_requests=max_parallel_file_requests if use_folder_scoped_user_drive_listing else 1,
            )
            listing_query_mode = listing_batch["listing_query_mode"]

            for page_data in listing_batch["pages"]:
                active_folder_id = page_data["folder_id"]
                payload = page_data["payload"]
                files = payload.get("files") or []
                if not isinstance(files, list):
                    raise ValueError("Google Drive files response must include a files list.")

                page_count += 1
                request_metrics.add(page_data["outcome"])
                page_exported_text_count = 0
                page_accepted_count = 0
                page_out_of_scope_count = 0
                page_ambiguous_scope_count = 0
                page_ambiguous_acl_count = 0
                page_acl_hidden_count = 0
                page_file_payloads: list[dict[str, object]] = []
                page_raw_documents: dict[str, dict[str, object]] = {}
                page_normalized_payloads: list[dict[str, object]] = []
                page_accepted_raw_documents: dict[str, dict[str, object]] = {}

                for file_payload in files:
                    if not isinstance(file_payload, dict):
                        continue
                    file_id = normalize_optional_string(file_payload.get("id"))
                    if file_id is not None and file_id in seen_file_ids:
                        continue
                    if (
                        active_folder_id is not None
                        and normalize_optional_string(file_payload.get("mimeType")) == "application/vnd.google-apps.folder"
                        and file_id is not None
                        and file_id not in traversed_folder_ids
                    ):
                        pending_folder_states.append({"folder_id": file_id, "page_token": None})

                    if file_id is not None:
                        seen_file_ids.add(file_id)
                        page_raw_documents[file_id] = file_payload
                    page_file_payloads.append(file_payload)

                page_results = self._payload_builder.build_payload_batch(
                    file_payloads=page_file_payloads,
                    access_token_manager=access_token_manager,
                    request_policy=request_policy,
                    drive_id=drive_id,
                    drive_scope=drive_scope,
                    folder_ids=folder_ids,
                    default_principals=default_principals,
                    ignored_mime_type_prefixes=ignored_mime_type_prefixes,
                    max_file_size_bytes=max_file_size_bytes,
                    folder_cache=folder_cache,
                    drive_name_cache=drive_name_cache,
                    permission_cache=permission_cache,
                    listed_parent_folder_id=active_folder_id,
                    max_parallel_file_requests=max_parallel_file_requests,
                )

                for build_result in page_results:
                    request_metrics.extend(build_result.request_metrics)
                    if build_result.file_id is None:
                        continue
                    if build_result.text_export_failed:
                        text_export_error_count += 1
                        append_log_sample(text_export_error_file_ids, build_result.file_id)
                    if build_result.scope_status == "ignored":
                        ignored_mime_count += 1
                        append_log_sample(ignored_mime_file_ids, build_result.file_id)
                        continue
                    if build_result.scope_status == "too_large":
                        skipped_large_file_count += 1
                        append_log_sample(skipped_large_file_ids, build_result.file_id)
                        continue
                    if build_result.scope_status == "unknown":
                        ambiguous_scope_count += 1
                        page_ambiguous_scope_count += 1
                        append_log_sample(ambiguous_scope_file_ids, build_result.file_id)
                        continue
                    if build_result.scope_status == "out_of_scope":
                        out_of_scope_count += 1
                        page_out_of_scope_count += 1
                        append_log_sample(out_of_scope_file_ids, build_result.file_id)
                        continue
                    if build_result.acl_status != "known":
                        ambiguous_acl_count += 1
                        page_ambiguous_acl_count += 1
                        append_log_sample(ambiguous_acl_file_ids, build_result.file_id)
                        if is_incremental:
                            removed_external_ids.add(build_result.file_id)
                            acl_hidden_count += 1
                            page_acl_hidden_count += 1
                        continue
                    if build_result.normalized_payload is None:
                        continue

                    page_normalized_payloads.append(build_result.normalized_payload)
                    page_accepted_count += 1
                    raw_document = page_raw_documents.get(build_result.file_id)
                    if raw_document is not None:
                        page_accepted_raw_documents[f"google_drive:{build_result.file_id}"] = raw_document
                    if build_result.text_exported:
                        exported_text_count += 1
                        page_exported_text_count += 1
                    next_cursor = max_cursor(next_cursor, build_result.updated_at)

                if batch_handler is None:
                    normalized_payloads.extend(page_normalized_payloads)
                    raw_documents.update(page_accepted_raw_documents)
                elif page_normalized_payloads:
                    batch_handler(tuple(page_normalized_payloads), page_accepted_raw_documents)
                accepted_document_count += len(page_normalized_payloads)

                next_page_token = normalize_optional_string(payload.get("nextPageToken"))
                logger.debug(
                    "google_drive_listing_page_finished drive_scope=%s drive_id=%s page=%s files=%s accepted=%s exported_text=%s out_of_scope=%s ambiguous_scope=%s ambiguous_acl=%s acl_hidden=%s next_page_token=%s total_documents=%s scope_folder_id=%s",
                    drive_scope,
                    drive_id or "none",
                    page_count,
                    len(files),
                    page_accepted_count,
                    page_exported_text_count,
                    page_out_of_scope_count,
                    page_ambiguous_scope_count,
                    page_ambiguous_acl_count,
                    page_acl_hidden_count,
                    next_page_token or "none",
                    accepted_document_count,
                    active_folder_id or "none",
                )

                if use_folder_scoped_user_drive_listing:
                    if active_folder_id is not None and next_page_token is not None:
                        pending_folder_states.insert(0, {"folder_id": active_folder_id, "page_token": next_page_token})
                else:
                    page_token = next_page_token

            if not use_folder_scoped_user_drive_listing and page_token is None:
                break

        next_cursor_state: dict[str, object] = {
            "kind": "google_drive.modified_time",
            "modified_time_after": next_cursor,
            "folder_ids": folder_ids,
        }
        if drive_id:
            next_cursor_state["drive_id"] = drive_id
        if drive_scope != "shared_drive":
            next_cursor_state["drive_scope"] = drive_scope
        cursor_source = "modifiedTime"
        cursor_strategy = "modified_time"
        if not is_incremental:
            start_page_token, token_outcome = self._client.fetch_start_page_token(
                drive_id=drive_id,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
            )
            request_metrics.add(token_outcome)
            if start_page_token:
                next_cursor_state = build_google_drive_change_cursor_state(
                    start_page_token=start_page_token,
                    drive_scope=drive_scope,
                    drive_id=drive_id,
                    folder_ids=folder_ids,
                )
                cursor_source = "startPageToken"
                cursor_strategy = "change_token_recovery" if recovery_reason else "change_token_seed"

        logger.info(
            "google_drive_listing_completed drive_scope=%s drive_id=%s pages=%s documents=%s exported_text=%s removed_external_ids=%s cursor_strategy=%s out_of_scope=%s ambiguous_scope=%s ambiguous_acl=%s acl_hidden=%s ignored_mime=%s skipped_large_file=%s retries=%s rate_limit_retries=%s backoff_seconds=%.3f",
            drive_scope,
            drive_id or "none",
            page_count,
            accepted_document_count,
            exported_text_count,
            len(removed_external_ids),
            cursor_strategy,
            out_of_scope_count,
            ambiguous_scope_count,
            ambiguous_acl_count,
            acl_hidden_count,
            ignored_mime_count,
            skipped_large_file_count,
            request_metrics.retry_count,
            request_metrics.rate_limit_retry_count,
            request_metrics.backoff_seconds,
        )
        log_google_drive_attention(
            drive_scope=drive_scope,
            drive_id=drive_id,
            out_of_scope_count=out_of_scope_count,
            out_of_scope_file_ids=out_of_scope_file_ids,
            ambiguous_scope_count=ambiguous_scope_count,
            ambiguous_scope_file_ids=ambiguous_scope_file_ids,
            ambiguous_acl_count=ambiguous_acl_count,
            ambiguous_acl_file_ids=ambiguous_acl_file_ids,
            text_export_error_count=text_export_error_count,
            text_export_error_file_ids=text_export_error_file_ids,
            ignored_mime_count=ignored_mime_count,
            ignored_mime_file_ids=ignored_mime_file_ids,
            skipped_large_file_count=skipped_large_file_count,
            skipped_large_file_ids=skipped_large_file_ids,
            removed_external_ids=removed_external_ids,
        )

        return FetchResult(
            connector_type="google_drive",
            payloads=tuple(normalized_payloads) if batch_handler is None else (),
            raw_documents=raw_documents if batch_handler is None else {},
            next_cursor=next_cursor,
            next_cursor_state=next_cursor_state,
            is_complete_snapshot=not is_incremental,
            stats={
                "fetched_count": accepted_document_count,
                "exported_text_count": exported_text_count,
                "cursor_source": cursor_source,
                "cursor_strategy": cursor_strategy,
                "recovery_reason": recovery_reason,
                "page_count": page_count,
                "out_of_scope_count": out_of_scope_count,
                "ambiguous_scope_count": ambiguous_scope_count,
                "ambiguous_acl_count": ambiguous_acl_count,
                "acl_hidden_count": acl_hidden_count,
                "ignored_mime_count": ignored_mime_count,
                "skipped_large_file_count": skipped_large_file_count,
                "text_export_error_count": text_export_error_count,
                "fail_closed_removed_document_count": acl_hidden_count,
                "request_retry_count": request_metrics.retry_count,
                "rate_limit_retry_count": request_metrics.rate_limit_retry_count,
                "request_backoff_seconds": round(request_metrics.backoff_seconds, 3),
            },
            removed_external_ids=tuple(sorted(removed_external_ids)),
        )

    def _request_listing_pages(
        self,
        *,
        access_token_manager,
        request_policy: RequestPolicy,
        drive_id: str | None,
        query: str,
        page_size: int,
        drive_scope: str,
        is_incremental: bool,
        accepted_document_count: int,
        listing_states: list[dict[str, str | None]],
        listing_query_mode: str,
        max_parallel_requests: int,
    ) -> GoogleDriveListingBatch:
        if not listing_states:
            return {"pages": [], "listing_query_mode": listing_query_mode}

        request_count = max(1, min(max_parallel_requests, len(listing_states)))
        if request_count == 1:
            pages: list[GoogleDriveListingPage] = []
            resolved_listing_query_mode = listing_query_mode
            for index, listing_state in enumerate(listing_states, start=1):
                page = self._request_listing_page(
                    access_token_manager=access_token_manager,
                    request_policy=request_policy,
                    drive_id=drive_id,
                    query=query,
                    page_size=page_size,
                    drive_scope=drive_scope,
                    is_incremental=is_incremental,
                    accepted_document_count=accepted_document_count,
                    page_number_hint=index,
                    folder_id=normalize_optional_string(listing_state.get("folder_id")),
                    page_token=normalize_optional_string(listing_state.get("page_token")),
                    listing_query_mode=resolved_listing_query_mode,
                )
                pages.append(page)
                resolved_listing_query_mode = degrade_google_drive_query_mode(
                    resolved_listing_query_mode,
                    page["listing_query_mode"],
                )
            return {"pages": pages, "listing_query_mode": resolved_listing_query_mode}

        with ThreadPoolExecutor(max_workers=request_count) as executor:
            futures = [
                executor.submit(
                    self._request_listing_page,
                    access_token_manager=access_token_manager,
                    request_policy=request_policy,
                    drive_id=drive_id,
                    query=query,
                    page_size=page_size,
                    drive_scope=drive_scope,
                    is_incremental=is_incremental,
                    accepted_document_count=accepted_document_count,
                    page_number_hint=index,
                    folder_id=normalize_optional_string(listing_state.get("folder_id")),
                    page_token=normalize_optional_string(listing_state.get("page_token")),
                    listing_query_mode=listing_query_mode,
                )
                for index, listing_state in enumerate(listing_states, start=1)
            ]
            pages = [future.result() for future in futures]

        resolved_listing_query_mode = listing_query_mode
        for page in pages:
            resolved_listing_query_mode = degrade_google_drive_query_mode(
                resolved_listing_query_mode,
                page["listing_query_mode"],
            )
        return {"pages": pages, "listing_query_mode": resolved_listing_query_mode}

    def _request_listing_page(
        self,
        *,
        access_token_manager,
        request_policy: RequestPolicy,
        drive_id: str | None,
        query: str,
        page_size: int,
        drive_scope: str,
        is_incremental: bool,
        accepted_document_count: int,
        page_number_hint: int,
        folder_id: str | None,
        page_token: str | None,
        listing_query_mode: str,
    ) -> GoogleDriveListingPage:
        logger.debug(
            "google_drive_listing_page_started drive_scope=%s drive_id=%s page=%s page_token=%s incremental=%s current_document_count=%s scope_folder_id=%s",
            drive_scope,
            drive_id or "none",
            page_number_hint,
            page_token or "none",
            is_incremental,
            accepted_document_count,
            folder_id or "none",
        )
        listing_query = (
            build_google_drive_folder_children_query(
                parent_folder_id=folder_id,
                query=query,
                page_size=page_size,
                page_token=page_token,
            )
            if folder_id is not None
            else build_google_drive_files_query(
                drive_id=drive_id,
                query=query,
                page_size=page_size,
                page_token=page_token,
            )
        )
        listing_query = apply_google_drive_query_mode(listing_query, listing_query_mode)
        outcome, resolved_query_mode = self._client.request_google_drive_page_with_inline_permissions_fallback(
            url="https://www.googleapis.com/drive/v3/files",
            access_token_manager=access_token_manager,
            request_policy=request_policy,
            query=listing_query,
            operation_name="files.list",
        )
        return {
            "folder_id": folder_id,
            "page_token": page_token,
            "payload": decode_json_response(outcome.response),
            "outcome": outcome,
            "listing_query_mode": resolved_query_mode,
        }

    def _fetch_changes(
        self,
        *,
        access_token_manager,
        drive_id: str | None,
        drive_scope: str,
        folder_ids: list[str],
        page_size: int,
        request_policy: RequestPolicy,
        default_principals: list[str],
        ignored_mime_type_prefixes: tuple[str, ...],
        cursor_state: dict[str, object] | None,
        max_parallel_file_requests: int = DEFAULT_GOOGLE_DRIVE_MAX_PARALLEL_FILE_REQUESTS,
        max_file_size_bytes: int | None = None,
        batch_handler: FetchBatchHandler | None = None,
        progress_handler: FetchProgressHandler | None = None,
    ) -> FetchResult:
        start_page_token = read_google_drive_change_token(cursor_state)
        if not start_page_token:
            return self._fetch_listing(
                access_token_manager=access_token_manager,
                drive_id=drive_id,
                drive_scope=drive_scope,
                folder_ids=folder_ids,
                page_size=page_size,
                request_policy=request_policy,
                default_principals=default_principals,
                ignored_mime_type_prefixes=ignored_mime_type_prefixes,
                modified_time_after=None,
                max_parallel_file_requests=max_parallel_file_requests,
                max_file_size_bytes=max_file_size_bytes,
                batch_handler=batch_handler,
                progress_handler=progress_handler,
            )

        next_cursor = None
        current_page_token = start_page_token
        new_start_page_token = start_page_token
        normalized_payloads: list[dict[str, object]] = []
        raw_documents: dict[str, dict[str, object]] = {}
        accepted_document_count = 0
        removed_external_ids: set[str] = set()
        exported_text_count = 0
        page_count = 0
        request_metrics = RequestMetrics()
        folder_cache: dict[str, tuple[str, tuple[str, ...]]] = {}
        drive_name_cache: dict[str, str | None] = {}
        permission_cache: dict[str, tuple[tuple[str, ...], str]] = {}
        out_of_scope_count = 0
        ambiguous_scope_count = 0
        ambiguous_acl_count = 0
        acl_hidden_count = 0
        missing_file_count = 0
        text_export_error_count = 0
        ignored_mime_count = 0
        skipped_large_file_count = 0
        ambiguous_scope_file_ids: list[str] = []
        ambiguous_acl_file_ids: list[str] = []
        out_of_scope_file_ids: list[str] = []
        missing_file_ids: list[str] = []
        text_export_error_file_ids: list[str] = []
        ignored_mime_file_ids: list[str] = []
        skipped_large_file_ids: list[str] = []
        changes_query_mode = GOOGLE_DRIVE_QUERY_MODE_INLINE

        while current_page_token:
            if progress_handler is not None:
                progress_handler(
                    {
                        "phase": "fetching",
                        "message": f"Fetching Google Drive changes page {page_count + 1}",
                        "page_count": page_count,
                        "accepted_document_count": accepted_document_count,
                        "removed_document_count": len(removed_external_ids),
                    }
                )
            next_page_number = page_count + 1
            logger.debug(
                "google_drive_changes_page_started drive_scope=%s drive_id=%s page=%s page_token=%s current_document_count=%s removed_external_ids=%s",
                drive_scope,
                drive_id or "none",
                next_page_number,
                current_page_token,
                accepted_document_count,
                len(removed_external_ids),
            )
            changes_query = apply_google_drive_query_mode(
                build_google_drive_changes_query(
                    drive_id=drive_id,
                    page_size=page_size,
                    page_token=current_page_token,
                ),
                changes_query_mode,
            )
            outcome, changes_query_mode = self._client.request_google_drive_page_with_inline_permissions_fallback(
                url="https://www.googleapis.com/drive/v3/changes",
                access_token_manager=access_token_manager,
                request_policy=request_policy,
                query=changes_query,
                operation_name="changes.list",
            )
            response = outcome.response
            if response.status_code == 410:
                return self._fetch_listing(
                    access_token_manager=access_token_manager,
                    drive_id=drive_id,
                    drive_scope=drive_scope,
                    folder_ids=folder_ids,
                    page_size=page_size,
                    request_policy=request_policy,
                    default_principals=default_principals,
                    ignored_mime_type_prefixes=ignored_mime_type_prefixes,
                    modified_time_after=None,
                    recovery_reason="invalid_change_token",
                    max_parallel_file_requests=max_parallel_file_requests,
                    max_file_size_bytes=max_file_size_bytes,
                    batch_handler=batch_handler,
                )

            payload = decode_json_response(response)
            changes = payload.get("changes") or []
            if not isinstance(changes, list):
                raise ValueError("Google Drive changes response must include a changes list.")

            page_count += 1
            request_metrics.add(outcome)
            page_exported_text_count = 0
            page_accepted_count = 0
            page_removed_count = 0
            page_missing_file_count = 0
            page_out_of_scope_count = 0
            page_ambiguous_scope_count = 0
            page_ambiguous_acl_count = 0
            page_acl_hidden_count = 0
            page_file_payloads: list[dict[str, object]] = []
            page_raw_documents: dict[str, dict[str, object]] = {}
            page_normalized_payloads: list[dict[str, object]] = []
            page_accepted_raw_documents: dict[str, dict[str, object]] = {}

            for change in changes:
                if not isinstance(change, dict):
                    continue
                file_id = normalize_optional_string(change.get("fileId"))
                if not file_id:
                    continue
                if bool(change.get("removed")):
                    removed_external_ids.add(file_id)
                    page_removed_count += 1
                    continue

                file_payload = change.get("file") if isinstance(change.get("file"), dict) else None
                if file_payload is None:
                    removed_external_ids.add(file_id)
                    missing_file_count += 1
                    page_missing_file_count += 1
                    append_log_sample(missing_file_ids, file_id)
                    continue

                page_file_payloads.append(file_payload)
                page_raw_documents[file_id] = file_payload

            page_results = self._payload_builder.build_payload_batch(
                file_payloads=page_file_payloads,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
                drive_id=drive_id,
                drive_scope=drive_scope,
                folder_ids=folder_ids,
                default_principals=default_principals,
                ignored_mime_type_prefixes=ignored_mime_type_prefixes,
                max_file_size_bytes=max_file_size_bytes,
                folder_cache=folder_cache,
                drive_name_cache=drive_name_cache,
                permission_cache=permission_cache,
                max_parallel_file_requests=max_parallel_file_requests,
            )

            for build_result in page_results:
                request_metrics.extend(build_result.request_metrics)
                if build_result.file_id is None:
                    continue
                if build_result.text_export_failed:
                    text_export_error_count += 1
                    append_log_sample(text_export_error_file_ids, build_result.file_id)
                if build_result.scope_status == "ignored":
                    ignored_mime_count += 1
                    removed_external_ids.add(build_result.file_id)
                    append_log_sample(ignored_mime_file_ids, build_result.file_id)
                    continue
                if build_result.scope_status == "too_large":
                    skipped_large_file_count += 1
                    removed_external_ids.add(build_result.file_id)
                    append_log_sample(skipped_large_file_ids, build_result.file_id)
                    continue
                if build_result.scope_status == "unknown":
                    ambiguous_scope_count += 1
                    page_ambiguous_scope_count += 1
                    append_log_sample(ambiguous_scope_file_ids, build_result.file_id)
                    continue
                if build_result.scope_status == "out_of_scope":
                    removed_external_ids.add(build_result.file_id)
                    out_of_scope_count += 1
                    page_removed_count += 1
                    page_out_of_scope_count += 1
                    append_log_sample(out_of_scope_file_ids, build_result.file_id)
                    continue
                if build_result.acl_status != "known":
                    ambiguous_acl_count += 1
                    removed_external_ids.add(build_result.file_id)
                    acl_hidden_count += 1
                    page_removed_count += 1
                    page_ambiguous_acl_count += 1
                    page_acl_hidden_count += 1
                    append_log_sample(ambiguous_acl_file_ids, build_result.file_id)
                    continue
                if build_result.normalized_payload is None:
                    continue

                page_normalized_payloads.append(build_result.normalized_payload)
                page_accepted_count += 1
                raw_document = page_raw_documents.get(build_result.file_id)
                if raw_document is not None:
                    page_accepted_raw_documents[f"google_drive:{build_result.file_id}"] = raw_document
                if build_result.text_exported:
                    exported_text_count += 1
                    page_exported_text_count += 1
                next_cursor = max_cursor(next_cursor, build_result.updated_at)

            if batch_handler is None:
                normalized_payloads.extend(page_normalized_payloads)
                raw_documents.update(page_accepted_raw_documents)
            elif page_normalized_payloads:
                batch_handler(tuple(page_normalized_payloads), page_accepted_raw_documents)
            accepted_document_count += len(page_normalized_payloads)

            next_page_token = normalize_optional_string(payload.get("nextPageToken"))
            new_start_page_token = normalize_optional_string(payload.get("newStartPageToken")) or new_start_page_token
            current_page_token = next_page_token
            logger.debug(
                "google_drive_changes_page_finished drive_scope=%s drive_id=%s page=%s changes=%s accepted=%s exported_text=%s removed=%s missing_file=%s out_of_scope=%s ambiguous_scope=%s ambiguous_acl=%s acl_hidden=%s next_page_token=%s total_documents=%s total_removed=%s",
                drive_scope,
                drive_id or "none",
                page_count,
                len(changes),
                page_accepted_count,
                page_exported_text_count,
                page_removed_count,
                page_missing_file_count,
                page_out_of_scope_count,
                page_ambiguous_scope_count,
                page_ambiguous_acl_count,
                page_acl_hidden_count,
                current_page_token or "none",
                accepted_document_count,
                len(removed_external_ids),
            )

        logger.info(
            "google_drive_changes_completed drive_scope=%s drive_id=%s pages=%s documents=%s exported_text=%s removed_external_ids=%s missing_file=%s out_of_scope=%s ambiguous_scope=%s ambiguous_acl=%s acl_hidden=%s ignored_mime=%s skipped_large_file=%s retries=%s rate_limit_retries=%s backoff_seconds=%.3f",
            drive_scope,
            drive_id or "none",
            page_count,
            accepted_document_count,
            exported_text_count,
            len(removed_external_ids),
            missing_file_count,
            out_of_scope_count,
            ambiguous_scope_count,
            ambiguous_acl_count,
            acl_hidden_count,
            ignored_mime_count,
            skipped_large_file_count,
            request_metrics.retry_count,
            request_metrics.rate_limit_retry_count,
            request_metrics.backoff_seconds,
        )
        log_google_drive_attention(
            drive_scope=drive_scope,
            drive_id=drive_id,
            out_of_scope_count=out_of_scope_count,
            out_of_scope_file_ids=out_of_scope_file_ids,
            ambiguous_scope_count=ambiguous_scope_count,
            ambiguous_scope_file_ids=ambiguous_scope_file_ids,
            ambiguous_acl_count=ambiguous_acl_count,
            ambiguous_acl_file_ids=ambiguous_acl_file_ids,
            text_export_error_count=text_export_error_count,
            text_export_error_file_ids=text_export_error_file_ids,
            ignored_mime_count=ignored_mime_count,
            ignored_mime_file_ids=ignored_mime_file_ids,
            skipped_large_file_count=skipped_large_file_count,
            skipped_large_file_ids=skipped_large_file_ids,
            missing_file_count=missing_file_count,
            missing_file_ids=missing_file_ids,
            removed_external_ids=removed_external_ids,
        )

        return FetchResult(
            connector_type="google_drive",
            payloads=tuple(normalized_payloads) if batch_handler is None else (),
            raw_documents=raw_documents if batch_handler is None else {},
            next_cursor=next_cursor,
            next_cursor_state=build_google_drive_change_cursor_state(
                start_page_token=new_start_page_token,
                drive_scope=drive_scope,
                drive_id=drive_id,
                folder_ids=folder_ids,
            ),
            is_complete_snapshot=False,
            stats={
                "fetched_count": accepted_document_count,
                "exported_text_count": exported_text_count,
                "cursor_source": "changes.startPageToken",
                "cursor_strategy": "change_token",
                "page_count": page_count,
                "out_of_scope_count": out_of_scope_count,
                "ambiguous_scope_count": ambiguous_scope_count,
                "ambiguous_acl_count": ambiguous_acl_count,
                "acl_hidden_count": acl_hidden_count,
                "missing_file_count": missing_file_count,
                "ignored_mime_count": ignored_mime_count,
                "skipped_large_file_count": skipped_large_file_count,
                "text_export_error_count": text_export_error_count,
                "fail_closed_removed_document_count": acl_hidden_count + missing_file_count,
                "removed_change_count": len(removed_external_ids),
                "request_retry_count": request_metrics.retry_count,
                "rate_limit_retry_count": request_metrics.rate_limit_retry_count,
                "request_backoff_seconds": round(request_metrics.backoff_seconds, 3),
            },
            removed_external_ids=tuple(sorted(removed_external_ids)),
        )


def append_log_sample(sample: list[str], file_id: str) -> None:
    if len(sample) >= MAX_LOG_SAMPLE_IDS or file_id in sample:
        return
    sample.append(file_id)


def degrade_google_drive_query_mode(current_mode: str, candidate_mode: str) -> str:
    current_rank = _GOOGLE_DRIVE_QUERY_MODE_ORDER.get(current_mode, 0)
    candidate_rank = _GOOGLE_DRIVE_QUERY_MODE_ORDER.get(candidate_mode, 0)
    if candidate_rank > current_rank:
        return candidate_mode
    return current_mode


def resolve_google_drive_max_file_size_bytes(config_json: dict[str, object]) -> int | None:
    max_file_size_bytes = read_positive_int(config_json.get("max_file_size_bytes"), default=0)
    if max_file_size_bytes > 0:
        return max_file_size_bytes
    max_file_size_mb = read_positive_int(config_json.get("max_file_size_mb"), default=0)
    if max_file_size_mb > 0:
        return max_file_size_mb * 1024 * 1024
    return DEFAULT_GOOGLE_DRIVE_MAX_FILE_SIZE_BYTES


def log_google_drive_attention(
    *,
    drive_scope: str,
    drive_id: str | None,
    out_of_scope_count: int,
    out_of_scope_file_ids: list[str],
    ambiguous_scope_count: int,
    ambiguous_scope_file_ids: list[str],
    ambiguous_acl_count: int,
    ambiguous_acl_file_ids: list[str],
    text_export_error_count: int,
    text_export_error_file_ids: list[str],
    ignored_mime_count: int,
    ignored_mime_file_ids: list[str],
    skipped_large_file_count: int,
    skipped_large_file_ids: list[str],
    removed_external_ids: set[str],
    missing_file_count: int = 0,
    missing_file_ids: list[str] | None = None,
) -> None:
    if (
        out_of_scope_count == 0
        and ambiguous_scope_count == 0
        and ambiguous_acl_count == 0
        and text_export_error_count == 0
        and ignored_mime_count == 0
        and skipped_large_file_count == 0
        and missing_file_count == 0
    ):
        return
    logger.warning(
        "google_drive_fetch_attention drive_scope=%s drive_id=%s ambiguous_acl=%s ambiguous_acl_sample=%s ambiguous_scope=%s ambiguous_scope_sample=%s out_of_scope=%s out_of_scope_sample=%s missing_file=%s missing_file_sample=%s ignored_mime=%s ignored_mime_sample=%s skipped_large_file=%s skipped_large_file_sample=%s text_export_errors=%s text_export_error_sample=%s removed_external_ids=%s",
        drive_scope,
        drive_id or "none",
        ambiguous_acl_count,
        ambiguous_acl_file_ids,
        ambiguous_scope_count,
        ambiguous_scope_file_ids,
        out_of_scope_count,
        out_of_scope_file_ids,
        missing_file_count,
        missing_file_ids or [],
        ignored_mime_count,
        ignored_mime_file_ids,
        skipped_large_file_count,
        skipped_large_file_ids,
        text_export_error_count,
        text_export_error_file_ids,
        len(removed_external_ids),
    )

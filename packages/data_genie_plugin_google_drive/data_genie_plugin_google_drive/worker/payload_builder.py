from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Lock
from typing import Any

from app.connectors.common import RequestMetrics, RequestPolicy, normalize_optional_string, read_string_list_config

from data_genie_plugin_google_drive.worker.client import GoogleDriveClient
from data_genie_plugin_google_drive.worker.constants import DEFAULT_GOOGLE_DRIVE_MAX_PARALLEL_FILE_REQUESTS, logger
from data_genie_plugin_google_drive.worker.oauth import GoogleDriveAccessTokenManager


@dataclass(frozen=True, slots=True)
class GoogleDrivePayloadBuildResult:
    file_id: str | None
    normalized_payload: dict[str, Any] | None
    request_metrics: RequestMetrics
    scope_status: str
    acl_status: str
    text_exported: bool
    text_export_failed: bool
    updated_at: str | None


class GoogleDrivePayloadBuilder:
    def __init__(self, client: GoogleDriveClient) -> None:
        self._client = client

    def build_payload_batch(
        self,
        *,
        file_payloads: list[dict[str, Any]],
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
        drive_id: str | None,
        drive_scope: str,
        folder_ids: list[str],
        default_principals: list[str],
        ignored_mime_type_prefixes: tuple[str, ...],
        max_file_size_bytes: int | None,
        folder_cache: dict[str, tuple[str, tuple[str, ...]]],
        drive_name_cache: dict[str, str | None],
        permission_cache: dict[str, tuple[tuple[str, ...], str]] | None = None,
        listed_parent_folder_id: str | None = None,
        max_parallel_file_requests: int = DEFAULT_GOOGLE_DRIVE_MAX_PARALLEL_FILE_REQUESTS,
    ) -> list[GoogleDrivePayloadBuildResult]:
        if not file_payloads:
            return []

        folder_cache_lock = Lock()
        drive_name_cache_lock = Lock()
        permission_cache_lock = Lock()
        if max_parallel_file_requests <= 1 or len(file_payloads) <= 1:
            return [
                self._build_payload(
                    file_payload=file_payload,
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
                    folder_cache_lock=folder_cache_lock,
                    drive_name_cache_lock=drive_name_cache_lock,
                    permission_cache=permission_cache,
                    permission_cache_lock=permission_cache_lock,
                    listed_parent_folder_id=listed_parent_folder_id,
                )
                for file_payload in file_payloads
            ]

        max_workers = min(max_parallel_file_requests, len(file_payloads))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [
                executor.submit(
                    self._build_payload,
                    file_payload=file_payload,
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
                    folder_cache_lock=folder_cache_lock,
                    drive_name_cache_lock=drive_name_cache_lock,
                    permission_cache=permission_cache,
                    permission_cache_lock=permission_cache_lock,
                    listed_parent_folder_id=listed_parent_folder_id,
                )
                for file_payload in file_payloads
            ]
            return [future.result() for future in futures]

    def _build_payload(
        self,
        *,
        file_payload: dict[str, Any],
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
        drive_id: str | None,
        drive_scope: str,
        folder_ids: list[str],
        default_principals: list[str],
        ignored_mime_type_prefixes: tuple[str, ...],
        max_file_size_bytes: int | None,
        folder_cache: dict[str, tuple[str, tuple[str, ...]]],
        drive_name_cache: dict[str, str | None],
        folder_cache_lock: Lock | None = None,
        drive_name_cache_lock: Lock | None = None,
        permission_cache: dict[str, tuple[tuple[str, ...], str]] | None = None,
        permission_cache_lock: Lock | None = None,
        listed_parent_folder_id: str | None = None,
    ) -> GoogleDrivePayloadBuildResult:
        file_id = normalize_optional_string(file_payload.get("id"))
        if not file_id:
            return GoogleDrivePayloadBuildResult(
                file_id=None,
                normalized_payload=None,
                request_metrics=RequestMetrics(),
                scope_status="in_scope",
                acl_status="known",
                text_exported=False,
                text_export_failed=False,
                updated_at=None,
            )

        file_name = normalize_optional_string(file_payload.get("name")) or file_id
        logger.debug(
            "google_drive_file_build_started file_id=%s name=%s mime_type=%s drive_scope=%s drive_id=%s",
            file_id,
            file_name,
            normalize_optional_string(file_payload.get("mimeType")) or "none",
            drive_scope,
            drive_id or "none",
        )
        request_metrics = RequestMetrics()
        effective_file_payload = file_payload
        if listed_parent_folder_id is not None and not read_string_list_config(file_payload.get("parents")):
            effective_file_payload = {
                **file_payload,
                "parents": [listed_parent_folder_id],
            }
        path, ancestor_folder_ids, unresolved_parent_ids, path_outcomes = self._client.resolve_path(
            file_payload=effective_file_payload,
            access_token_manager=access_token_manager,
            request_policy=request_policy,
            folder_cache=folder_cache,
            drive_name_cache=drive_name_cache,
            folder_cache_lock=folder_cache_lock,
            drive_name_cache_lock=drive_name_cache_lock,
        )
        for path_outcome in path_outcomes:
            request_metrics.add(path_outcome)
        path_for_log = format_google_drive_path_for_log(path)
        full_path_for_log = format_google_drive_full_path_for_log(path, file_name)

        parent_ids = read_string_list_config(effective_file_payload.get("parents"))
        is_in_scope = is_google_drive_file_in_scope(
            folder_ids=folder_ids,
            parent_ids=parent_ids,
            ancestor_folder_ids=ancestor_folder_ids,
        )
        logger.debug(
            "google_drive_file_scope_resolved file_id=%s name=%s path=%s full_path=%s parent_ids=%s ancestor_folder_ids=%s unresolved_parent_ids=%s in_scope=%s",
            file_id,
            file_name,
            path_for_log,
            full_path_for_log,
            parent_ids,
            ancestor_folder_ids,
            unresolved_parent_ids,
            is_in_scope,
        )
        modified_time = normalize_optional_string(file_payload.get("modifiedTime"))
        if folder_ids and not parent_ids:
            logger.warning(
                "google_drive_file_scope_ambiguous file_id=%s name=%s path=%s full_path=%s reason=missing_parent_ids",
                file_id,
                file_name,
                path_for_log,
                full_path_for_log,
            )
            return GoogleDrivePayloadBuildResult(
                file_id=file_id,
                normalized_payload=None,
                request_metrics=request_metrics,
                scope_status="unknown",
                acl_status="known",
                text_exported=False,
                text_export_failed=False,
                updated_at=modified_time,
            )
        if not is_in_scope and unresolved_parent_ids:
            logger.warning(
                "google_drive_file_scope_ambiguous file_id=%s name=%s path=%s full_path=%s reason=unresolved_parent_ids unresolved_parent_ids=%s",
                file_id,
                file_name,
                path_for_log,
                full_path_for_log,
                unresolved_parent_ids,
            )
            return GoogleDrivePayloadBuildResult(
                file_id=file_id,
                normalized_payload=None,
                request_metrics=request_metrics,
                scope_status="unknown",
                acl_status="known",
                text_exported=False,
                text_export_failed=False,
                updated_at=modified_time,
            )
        if not is_in_scope:
            logger.info(
                "google_drive_file_out_of_scope file_id=%s name=%s path=%s full_path=%s",
                file_id,
                file_name,
                path_for_log,
                full_path_for_log,
            )
            return GoogleDrivePayloadBuildResult(
                file_id=file_id,
                normalized_payload=None,
                request_metrics=request_metrics,
                scope_status="out_of_scope",
                acl_status="known",
                text_exported=False,
                text_export_failed=False,
                updated_at=modified_time,
            )

        mime_type = normalize_optional_string(file_payload.get("mimeType"))
        if should_ignore_google_drive_mime_type(
            mime_type=mime_type,
            ignored_mime_type_prefixes=ignored_mime_type_prefixes,
        ):
            logger.info(
                "google_drive_file_ignored file_id=%s name=%s path=%s full_path=%s mime_type=%s",
                file_id,
                file_name,
                path_for_log,
                full_path_for_log,
                mime_type or "none",
            )
            return GoogleDrivePayloadBuildResult(
                file_id=file_id,
                normalized_payload=None,
                request_metrics=request_metrics,
                scope_status="ignored",
                acl_status="known",
                text_exported=False,
                text_export_failed=False,
                updated_at=modified_time,
            )
        permission_principals, permission_outcomes, acl_status = self._client.resolve_permission_principals(
            file_id=file_id,
            fallback_target_ids=[]
            if default_principals
            else [*parent_ids, *ancestor_folder_ids, *([drive_id] if drive_id else [])],
            access_token_manager=access_token_manager,
            request_policy=request_policy,
            inline_permissions=file_payload.get("permissions"),
            permission_cache=permission_cache,
            permission_cache_lock=permission_cache_lock,
        )
        logger.debug(
            "google_drive_acl_resolved file_id=%s name=%s path=%s full_path=%s acl_status=%s principal_count=%s permission_outcomes=%s",
            file_id,
            file_name,
            path_for_log,
            full_path_for_log,
            acl_status,
            len(permission_principals),
            len(permission_outcomes),
        )
        for permission_outcome in permission_outcomes:
            request_metrics.add(permission_outcome)
        if acl_status != "known":
            logger.warning(
                "google_drive_file_acl_ambiguous file_id=%s name=%s path=%s full_path=%s acl_status=%s",
                file_id,
                file_name,
                path_for_log,
                full_path_for_log,
                acl_status,
            )
            return GoogleDrivePayloadBuildResult(
                file_id=file_id,
                normalized_payload=None,
                request_metrics=request_metrics,
                scope_status="in_scope",
                acl_status=acl_status,
                text_exported=False,
                text_export_failed=False,
                updated_at=modified_time,
            )

        file_size_bytes, file_size_outcome = self._client.resolve_google_drive_file_size_bytes(
            file_id=file_id,
            file_payload=file_payload,
            mime_type=mime_type,
            access_token_manager=access_token_manager,
            request_policy=request_policy,
            max_file_size_bytes=max_file_size_bytes,
        )
        request_metrics.add(file_size_outcome)
        if max_file_size_bytes is not None and file_size_bytes is not None and file_size_bytes > max_file_size_bytes:
            logger.info(
                "google_drive_file_too_large file_id=%s name=%s path=%s full_path=%s file_size_bytes=%s max_file_size_bytes=%s mime_type=%s",
                file_id,
                file_name,
                path_for_log,
                full_path_for_log,
                file_size_bytes,
                max_file_size_bytes,
                mime_type or "none",
            )
            return GoogleDrivePayloadBuildResult(
                file_id=file_id,
                normalized_payload=None,
                request_metrics=request_metrics,
                scope_status="too_large",
                acl_status="known",
                text_exported=False,
                text_export_failed=False,
                updated_at=modified_time,
            )

        text_content = ""
        text_export_failed = False
        try:
            logger.debug(
                "google_drive_text_export_started file_id=%s name=%s path=%s full_path=%s mime_type=%s",
                file_id,
                file_name,
                path_for_log,
                full_path_for_log,
                mime_type or "none",
            )
            text_content, text_content_outcome = self._client.fetch_text_content(
                file_id=file_id,
                mime_type=mime_type,
                access_token_manager=access_token_manager,
                request_policy=request_policy,
            )
            request_metrics.add(text_content_outcome)
            logger.debug(
                "google_drive_text_export_finished file_id=%s name=%s path=%s full_path=%s exported=%s content_length=%s",
                file_id,
                file_name,
                path_for_log,
                full_path_for_log,
                bool(text_content),
                len(text_content),
            )
        except ValueError as exc:
            logger.warning(
                "google_drive_text_export_failed file_id=%s name=%s path=%s full_path=%s mime_type=%s error=%s",
                file_id,
                file_name,
                path_for_log,
                full_path_for_log,
                mime_type or "none",
                exc,
            )
            text_export_failed = True

        owners = []
        for owner in file_payload.get("owners") or []:
            if not isinstance(owner, dict):
                continue
            owner_value = normalize_optional_string(owner.get("displayName")) or normalize_optional_string(
                owner.get("emailAddress")
            )
            if owner_value:
                owners.append(owner_value)

        normalized_payload = {
            "id": file_id,
            "name": file_name,
            "drive_id": file_payload.get("driveId") or drive_id,
            "drive_scope": drive_scope,
            "path": path,
            "parent_ids": parent_ids,
            "scoped_folder_ids": resolve_google_drive_scoped_folder_ids(
                folder_ids=folder_ids,
                parent_ids=parent_ids,
                ancestor_folder_ids=ancestor_folder_ids,
            ),
            "owners": owners,
            "mime_type": mime_type,
            "web_view_link": file_payload.get("webViewLink"),
            "text_content": text_content,
            "updated_at": modified_time,
            "allowed_principal_ids": tuple(dict.fromkeys([*permission_principals, *default_principals])),
        }
        logger.info(
            "google_drive_file_build_completed file_id=%s name=%s path=%s full_path=%s text_exported=%s text_export_failed=%s allowed_principal_count=%s",
            file_id,
            file_name,
            path_for_log,
            full_path_for_log,
            bool(text_content),
            text_export_failed,
            len(normalized_payload["allowed_principal_ids"]),
        )
        return GoogleDrivePayloadBuildResult(
            file_id=file_id,
            normalized_payload=normalized_payload,
            request_metrics=request_metrics,
            scope_status="in_scope",
            acl_status=acl_status,
            text_exported=bool(text_content),
            text_export_failed=text_export_failed,
            updated_at=modified_time,
        )


def format_google_drive_path_for_log(path_segments: list[str]) -> str:
    return "/".join(segment for segment in path_segments if segment) or "none"


def format_google_drive_full_path_for_log(path_segments: list[str], file_name: str) -> str:
    return "/".join([*path_segments, file_name]) if path_segments else file_name


def is_google_drive_file_in_scope(
    *,
    folder_ids: list[str],
    parent_ids: list[str],
    ancestor_folder_ids: list[str],
) -> bool:
    if not folder_ids:
        return True
    ancestor_ids = set(parent_ids) | set(ancestor_folder_ids)
    return any(folder_id in ancestor_ids for folder_id in folder_ids)


def resolve_google_drive_scoped_folder_ids(
    *,
    folder_ids: list[str],
    parent_ids: list[str],
    ancestor_folder_ids: list[str],
) -> list[str]:
    if not folder_ids:
        return []
    ancestor_ids = set(parent_ids) | set(ancestor_folder_ids)
    return [folder_id for folder_id in folder_ids if folder_id in ancestor_ids]


def should_ignore_google_drive_mime_type(
    *,
    mime_type: str | None,
    ignored_mime_type_prefixes: tuple[str, ...],
) -> bool:
    if not mime_type:
        return False
    normalized_mime_type = mime_type.strip().lower()
    if not normalized_mime_type:
        return False
    return any(
        normalized_mime_type.startswith(prefix.strip().lower())
        for prefix in ignored_mime_type_prefixes
        if prefix.strip()
    )

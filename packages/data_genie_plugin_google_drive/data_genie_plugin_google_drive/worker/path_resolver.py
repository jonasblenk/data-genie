from __future__ import annotations

from threading import Lock
from typing import Any

from app.connectors.common import (
    ConnectorRequestContext,
    RequestOutcome,
    RequestPolicy,
    decode_json_response,
    normalize_optional_string,
    read_string_list_config,
)
from data_genie_plugin_google_drive.worker.oauth import GoogleDriveAccessTokenManager


class GoogleDrivePathResolver:
    def __init__(self, runtime: ConnectorRequestContext) -> None:
        self.runtime = runtime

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
        outcomes: list[RequestOutcome] = []
        drive_id = normalize_optional_string(file_payload.get("driveId"))
        drive_name: str | None = None

        if drive_id:
            with (drive_name_cache_lock or _NullLock()):
                drive_name = drive_name_cache.get(drive_id)
                drive_name_cached = drive_id in drive_name_cache
            if not drive_name_cached:
                drive_name, drive_outcome = self.fetch_drive_name(
                    drive_id=drive_id,
                    access_token_manager=access_token_manager,
                    request_policy=request_policy,
                )
                with (drive_name_cache_lock or _NullLock()):
                    drive_name_cache.setdefault(drive_id, drive_name)
                if drive_outcome is not None:
                    outcomes.append(drive_outcome)

        parent_ids = read_string_list_config(file_payload.get("parents"))
        path_segments: list[str] = []
        ancestor_folder_ids: list[str] = []
        unresolved_parent_ids: list[str] = []
        if drive_name:
            path_segments.append(drive_name)

        if parent_ids:
            resolved_parent_path: list[str] | None = None
            for parent_id in parent_ids:
                parent_path, parent_ancestor_folder_ids, missing_parent_ids, parent_outcomes = self.resolve_folder_chain(
                    folder_id=parent_id,
                    access_token_manager=access_token_manager,
                    request_policy=request_policy,
                    folder_cache=folder_cache,
                    folder_cache_lock=folder_cache_lock,
                    seen_folder_ids=set(),
                )
                outcomes.extend(parent_outcomes)
                if parent_path and resolved_parent_path is None:
                    resolved_parent_path = parent_path
                ancestor_folder_ids.extend(parent_ancestor_folder_ids)
                unresolved_parent_ids.extend(missing_parent_ids)

            if resolved_parent_path is not None:
                path_segments.extend(resolved_parent_path)

        return (
            path_segments,
            list(dict.fromkeys(ancestor_folder_ids)),
            list(dict.fromkeys(unresolved_parent_ids)),
            tuple(outcomes),
        )

    def resolve_folder_chain(
        self,
        *,
        folder_id: str,
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
        folder_cache: dict[str, tuple[str, tuple[str, ...]]],
        folder_cache_lock: Lock | None = None,
        seen_folder_ids: set[str],
    ) -> tuple[list[str], list[str], list[str], tuple[RequestOutcome, ...]]:
        if folder_id in seen_folder_ids:
            return [], [], [], ()
        with (folder_cache_lock or _NullLock()):
            cached_folder = folder_cache.get(folder_id)
        if cached_folder is not None:
            folder_name, parent_ids = cached_folder
            parent_path: list[str] = []
            ancestor_folder_ids: list[str] = []
            unresolved_parent_ids: list[str] = []
            outcomes: tuple[RequestOutcome, ...] = ()
            if parent_ids:
                resolved_parent_path: list[str] | None = None
                collected_outcomes: list[RequestOutcome] = []
                for parent_id in parent_ids:
                    candidate_path, candidate_ancestors, candidate_missing_ids, candidate_outcomes = self.resolve_folder_chain(
                        folder_id=parent_id,
                        access_token_manager=access_token_manager,
                        request_policy=request_policy,
                        folder_cache=folder_cache,
                        folder_cache_lock=folder_cache_lock,
                        seen_folder_ids={*seen_folder_ids, folder_id},
                    )
                    if candidate_path and resolved_parent_path is None:
                        resolved_parent_path = candidate_path
                    ancestor_folder_ids.extend(candidate_ancestors)
                    unresolved_parent_ids.extend(candidate_missing_ids)
                    collected_outcomes.extend(candidate_outcomes)
                parent_path = resolved_parent_path or []
                outcomes = tuple(collected_outcomes)
            return [*parent_path, folder_name], [*ancestor_folder_ids, folder_id], unresolved_parent_ids, outcomes

        folder_payload, outcome = self.fetch_folder_metadata(
            folder_id=folder_id,
            access_token_manager=access_token_manager,
            request_policy=request_policy,
        )
        if folder_payload is None:
            return [], [], [folder_id], (outcome,) if outcome is not None else ()

        folder_name = normalize_optional_string(folder_payload.get("name")) or folder_id
        parent_ids = tuple(read_string_list_config(folder_payload.get("parents")))
        with (folder_cache_lock or _NullLock()):
            folder_cache.setdefault(folder_id, (folder_name, parent_ids))

        parent_path: list[str] = []
        ancestor_folder_ids: list[str] = []
        unresolved_parent_ids: list[str] = []
        parent_outcomes: tuple[RequestOutcome, ...] = ()
        if parent_ids:
            resolved_parent_path: list[str] | None = None
            collected_outcomes: list[RequestOutcome] = []
            for parent_id in parent_ids:
                candidate_path, candidate_ancestors, candidate_missing_ids, candidate_outcomes = self.resolve_folder_chain(
                    folder_id=parent_id,
                    access_token_manager=access_token_manager,
                    request_policy=request_policy,
                    folder_cache=folder_cache,
                    folder_cache_lock=folder_cache_lock,
                    seen_folder_ids={*seen_folder_ids, folder_id},
                )
                if candidate_path and resolved_parent_path is None:
                    resolved_parent_path = candidate_path
                ancestor_folder_ids.extend(candidate_ancestors)
                unresolved_parent_ids.extend(candidate_missing_ids)
                collected_outcomes.extend(candidate_outcomes)
            parent_path = resolved_parent_path or []
            parent_outcomes = tuple(collected_outcomes)

        outcomes = ((outcome,) if outcome is not None else ()) + parent_outcomes
        return [*parent_path, folder_name], [*ancestor_folder_ids, folder_id], unresolved_parent_ids, outcomes

    def fetch_folder_metadata(
        self,
        *,
        folder_id: str,
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
        include_drive_id: bool = False,
    ) -> tuple[dict[str, Any] | None, RequestOutcome | None]:
        outcome = self.runtime.request_with_retries(
            method="GET",
            url=f"https://www.googleapis.com/drive/v3/files/{folder_id}",
            headers={
                "Authorization": f"Bearer {access_token_manager.get_access_token()}",
                "Accept": "application/json",
            },
            query={
                "supportsAllDrives": "true",
                "fields": "id,name,parents,mimeType" + (",driveId" if include_drive_id else ""),
            },
            request_policy=request_policy,
        )
        if outcome.response.status_code == 401 and access_token_manager.refresh_access_token_fn is not None:
            refreshed_access_token = access_token_manager.refresh_access_token(
                previous_access_token=access_token_manager.get_access_token(),
            )
            retry_outcome = self.runtime.request_with_retries(
                method="GET",
                url=f"https://www.googleapis.com/drive/v3/files/{folder_id}",
                headers={
                    "Authorization": f"Bearer {refreshed_access_token}",
                    "Accept": "application/json",
                },
                query={
                    "supportsAllDrives": "true",
                    "fields": "id,name,parents,mimeType" + (",driveId" if include_drive_id else ""),
                },
                request_policy=request_policy,
            )
            outcome = RequestOutcome(
                response=retry_outcome.response,
                retry_count=outcome.retry_count + retry_outcome.retry_count,
                rate_limit_retry_count=outcome.rate_limit_retry_count + retry_outcome.rate_limit_retry_count,
                backoff_seconds=outcome.backoff_seconds + retry_outcome.backoff_seconds,
            )
        if outcome.response.status_code >= 400:
            return None, outcome
        payload = decode_json_response(outcome.response)
        mime_type = normalize_optional_string(payload.get("mimeType"))
        if mime_type != "application/vnd.google-apps.folder":
            return None, outcome
        return payload, outcome

    def fetch_drive_name(
        self,
        *,
        drive_id: str,
        access_token_manager: GoogleDriveAccessTokenManager,
        request_policy: RequestPolicy,
    ) -> tuple[str | None, RequestOutcome | None]:
        outcome = self.runtime.request_with_retries(
            method="GET",
            url=f"https://www.googleapis.com/drive/v3/drives/{drive_id}",
            headers={
                "Authorization": f"Bearer {access_token_manager.get_access_token()}",
                "Accept": "application/json",
            },
            query={"fields": "name"},
            request_policy=request_policy,
        )
        if outcome.response.status_code == 401 and access_token_manager.refresh_access_token_fn is not None:
            refreshed_access_token = access_token_manager.refresh_access_token(
                previous_access_token=access_token_manager.get_access_token(),
            )
            retry_outcome = self.runtime.request_with_retries(
                method="GET",
                url=f"https://www.googleapis.com/drive/v3/drives/{drive_id}",
                headers={
                    "Authorization": f"Bearer {refreshed_access_token}",
                    "Accept": "application/json",
                },
                query={"fields": "name"},
                request_policy=request_policy,
            )
            outcome = RequestOutcome(
                response=retry_outcome.response,
                retry_count=outcome.retry_count + retry_outcome.retry_count,
                rate_limit_retry_count=outcome.rate_limit_retry_count + retry_outcome.rate_limit_retry_count,
                backoff_seconds=outcome.backoff_seconds + retry_outcome.backoff_seconds,
            )
        if outcome.response.status_code >= 400:
            return None, outcome
        payload = decode_json_response(outcome.response)
        return normalize_optional_string(payload.get("name")), outcome


class _NullLock:
    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool:
        return False

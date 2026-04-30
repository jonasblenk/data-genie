from __future__ import annotations
from data_genie_plugin_base import ConnectorType

from datetime import UTC, datetime
import logging
from io import BytesIO
from io import StringIO
import json
from socket import timeout as SocketTimeout
from threading import Barrier, BrokenBarrierError, Lock
from typing import Any, TypedDict, cast
from unittest.mock import MagicMock, patch
import uuid
from urllib.parse import parse_qs
from zipfile import ZipFile
from types import SimpleNamespace

import jwt
from app.connectors.common import read_string_list_config, require_string_config, resolve_string_config
from app.fetchers import ConnectorRequestContext, DefaultConnectorFetcher, HttpResponse, HttpTransport
from app.repository import ConnectorRecord
from app.secrets import StaticSecretResolver
from data_genie_plugin_google_drive.worker.oauth import GoogleDriveAccessTokenManager, GoogleDriveOAuthTokenBundle
from tests.transport import (
    GOOGLE_DRIVE_OAUTH_SECRET_REF,
    GOOGLE_DRIVE_OAUTH_SECRET_VALUE,
    GOOGLE_DRIVE_PERMISSION_FIELDS,
    BarrierTransport,
    ExactSequenceTransport,
    RecordingTransport,
    SequenceTransport,
    json_response,
)
from tests.factories import (
    adf_doc,
    build_google_drive_connector,
    build_xlsx_export,
    drive_folder,
    drive_name,
    drive_permission,
    drive_permissions,
)

TEST_SERVICE_ACCOUNT_PRIVATE_KEY = """-----BEGIN PRIVATE KEY-----
MIIEvAIBADANBgkqhkiG9w0BAQEFAASCBKYwggSiAgEAAoIBAQCwVo2hWgRo5ZUy
XgV1dz56+1RAm/2yqOT97nEpYG4ckdZzTlFkD5b7eaT/Pyo9Xu05MvEir26I11zz
rEAeewvO2ErE/Z45vc5qTx5VWD5cSbgtT8ZvYHTty1xHSMgNfJ0ftBvJLyoyuNxX
V7Dxofb9nVyCzpIaP7XcNF1YFyEDVoIsnts8LeezcZnHI9Rmu+J4mi8kqKQmLcu+
gGgm6rrsVxkmtgWjG/zGIDdDgZMS1B+zluU7ZpsZONye7B5tWb4GtgxfnPTmFmsF
yWSmG5mTc9UVb07n4+We9qscL4SogmmMnqF8j+e0sFYfMo+GDCtefEsKMEw2FHIZ
biAWrWSxAgMBAAECggEAA3+XTCLK2meCBnLJE71SFwLsQ/yt4G24K7WF6moIWGn1
FQQlWm4/Jfp4cVWIEzM4uTbI6lHZFPJSdl8hEoaJNtXufdDOSWgtM5ZVDFQCc+ne
gCYIbAAM5QU9oNU30TsUq7yMavktkorXJdoOhgZOYSLn4yYRmsW2Ab1kNxgv+a6+
nrVOsENKgudrd9HRujvYphxoJDkrzopyhG2NGyXS1/pUu1nml80IrgSntC3tdnkP
LT8mjyrZK5URch4yjGe9+cE3pF9pa5wXLhwDNfwn8Eu2Enc5yKTdFoq0JqbA7g16
lpMwByJF1UAOVV/hf7bs9gh1z5YHegu6DHCaVgD3dQKBgQDo3+wEdj/mrtOXb4JZ
HrGrxDp1T47clWQCw1qPzzf+Dm0f0ng5PXZB2runyKj6v14aq0DuRIb6E4l+N7BV
wuOcGrHl1CxLC+O+3szbi4DRF8893LZl52NWvIxfig0sXwC+fFoBMnkz4qzht9QW
xXjUuRdIoB9hbwR8OJb/hWZ0UwKBgQDB2V+Dusoim+JB+GVwj1wQwIfrzEH6qCse
EDOuEeTUN9H4hntlwat2qoyVnbqyyc8VjPoh+1x4pzVUPw8TfA5BcfGuwc+vcJop
TB80UodYXK57JjHzOgZhPl2i69t3l4OCzt10KVhkcsdTrJf9QxI9nASuSujlaEcI
UGPAuAFiawKBgEzmtT/79Lou/XzCvB7F/hIk6NEYhqrdQnuPG3bmDS1+ghbCICV2
4Hh6zQFpSDQVwfO4neaRBqnKjdr6dOa9RwCj6B9nY4Ec2gaL+MZ/WPizjiJ1ol4g
fTOFbC2YnyUJ8mr1EZvXmSLDNigL1qP2biKBROkcx4AbczW6UlLrMJw1AoGAGIMD
F+YjrzKk7pCZSx1ll9ywkzl10ls3cIq97jHnDIqua02eBuTxaITyV+zk8byhCemU
q31cWQlTrf53SpByQQZGeEGboGSNqdEtVPFmmd7GVV4kDMx2iA9ZycMnMj0fbQf5
arnbqn/1Anidk3HKua2jzeI9Bt0jtkJsCq95xVcCgYBxnKjQuo6YifAVSq1vpocY
7g9KqEh1el/HDXHY/JdJ4Ty/Ql9fghsxbJo1PyJIZJa/022e+lbE/6I3QrCB5ct8
+y3YKDDEA1bzm68N3ho4x9TOTWgoGXE+JbHxbnzl0HZmx+vMfzqnuNn80MWqChLr
+rgvIXyg+fr3NFEzu8U70w==
-----END PRIVATE KEY-----"""
def build_google_drive_fetcher(
    transport: HttpTransport,
    *,
    secret_ref: str = GOOGLE_DRIVE_OAUTH_SECRET_REF,
    secret_value: str = GOOGLE_DRIVE_OAUTH_SECRET_VALUE,
    persist_connector_credential=None,
) -> DefaultConnectorFetcher:
    return DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({secret_ref: secret_value}),
        transport=transport,
        persist_connector_credential=persist_connector_credential,
    )


def build_google_drive_modified_time_cursor_state(
    *,
    modified_time_after: str = "2026-03-18T00:00:00Z",
    drive_id: str = "drive-001",
    folder_ids: list[str] | None = None,
) -> dict[str, object]:
    cursor_state: dict[str, object] = {
        "kind": "google_drive.modified_time",
        "modified_time_after": modified_time_after,
        "drive_id": drive_id,
    }
    if folder_ids is not None:
        cursor_state["folder_ids"] = folder_ids
    return cursor_state


GOOGLE_DRIVE_LISTING_FIELDS_WITH_SIZE = (
    "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress),size,quotaBytesUsed),nextPageToken"
)


def build_drive_listing_query(
    *,
    page_size: int = 50,
    page_token: str | None = None,
    modified_time_after: str = "2026-03-18T00:00:00Z",
) -> tuple[tuple[str, object], ...]:
    return (
        ("corpora", "drive"),
        ("driveId", "drive-001"),
        ("fields", GOOGLE_DRIVE_LISTING_FIELDS_WITH_SIZE),
        ("includeItemsFromAllDrives", "true"),
        ("orderBy", "modifiedTime"),
        ("pageSize", page_size),
        ("pageToken", page_token),
        ("q", f"trashed = false and modifiedTime >= '{modified_time_after}'"),
        ("supportsAllDrives", "true"),
    )


def build_drive_listing_entry(
    *files: dict[str, object],
    page_size: int = 50,
    page_token: str | None = None,
    next_page_token: str | None = None,
    modified_time_after: str = "2026-03-18T00:00:00Z",
) -> dict[tuple[str, str, tuple[tuple[str, object], ...]], HttpResponse]:
    payload: dict[str, object] = {"files": list(files)}
    if next_page_token is not None:
        payload["nextPageToken"] = next_page_token
    return {
        (
            "GET",
            "https://www.googleapis.com/drive/v3/files",
            build_drive_listing_query(
                page_size=page_size,
                page_token=page_token,
                modified_time_after=modified_time_after,
            ),
        ): json_response(payload)
    }


def build_drive_name_entry(name: str = "Platform Shared Drive") -> dict[tuple[str, str, tuple[tuple[str, object], ...]], HttpResponse]:
    return {
        (
            "GET",
            "https://www.googleapis.com/drive/v3/drives/drive-001",
            (("fields", "name"),),
        ): json_response(drive_name(name))
    }


def build_drive_folder_entry(
    *,
    folder_id: str = "folder-123",
    name: str = "Roadmaps",
) -> dict[tuple[str, str, tuple[tuple[str, object], ...]], HttpResponse]:
    return {
        (
            "GET",
            f"https://www.googleapis.com/drive/v3/files/{folder_id}",
            (
                ("fields", "id,name,parents,mimeType"),
                ("supportsAllDrives", "true"),
            ),
        ): json_response(drive_folder(folder_id=folder_id, name=name))
    }


def build_drive_export_entry(
    *,
    file_id: str,
    body: bytes,
    mime_type: str = "text/plain",
) -> dict[tuple[str, str, tuple[tuple[str, object], ...]], HttpResponse]:
    query = (("mimeType", "text/plain"),) if mime_type == "text/plain" else (("alt", "media"),)
    return {
        (
            "GET",
            f"https://www.googleapis.com/drive/v3/files/{file_id}/export" if mime_type == "text/plain" else f"https://www.googleapis.com/drive/v3/files/{file_id}",
            query,
        ): HttpResponse(status_code=200, body=body, content_type=mime_type)
    }


def build_drive_permissions_entry(
    *,
    file_id: str,
    response: HttpResponse,
) -> dict[tuple[str, str, tuple[tuple[str, object], ...]], HttpResponse]:
    return {
        (
            "GET",
            f"https://www.googleapis.com/drive/v3/files/{file_id}/permissions",
            (
                ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                ("supportsAllDrives", "true"),
            ),
        ): response
    }


def test_jira_fetcher_builds_payloads_and_advances_cursor() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={
            "base_url": "https://jira.example.com",
            "project_keys": ["PLAT"],
            "deletion_reconcile_interval_hours": 999999,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="env:JIRA_TOKEN",
    )
    transport = RecordingTransport(
        {
            (
                "POST",
                "https://jira.example.com/rest/api/3/search/jql",
                (),
            ): json_response(
                {
                    "isLast": True,
                    "issues": [
                        {
                            "id": "10002",
                            "key": "PLAT-42",
                            "fields": {
                                "summary": "Fix connector retry logic",
                                "description": adf_doc("Retries should preserve cursor tokens."),
                                "comment": {
                                    "comments": [
                                        {
                                            "author": {"displayName": "Alex"},
                                            "body": adf_doc("Also add audit coverage."),
                                        }
                                    ]
                                },
                                "labels": ["backend"],
                                "status": {"name": "In Progress"},
                                "issuetype": {"name": "Task"},
                                "project": {"key": "PLAT"},
                                "reporter": {
                                    "accountId": "acct-1",
                                    "emailAddress": "mia@example.com",
                                },
                                "updated": "2026-03-19T15:00:00Z",
                            },
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/PLAT/permissionscheme",
                (),
            ): json_response({"id": 10000}),
            (
                "GET",
                "https://jira.example.com/rest/api/3/permissionscheme/10000/permission",
                (),
            ): json_response(
                {
                    "permissions": [
                        {
                            "permission": "BROWSE_PROJECTS",
                            "holder": {
                                "type": "group",
                                "parameter": "jira-software-users",
                                "value": "group-123",
                            },
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/group/member",
                (
                    ("groupId", "group-123"),
                    ("includeInactiveUsers", False),
                    ("maxResults", 50),
                    ("startAt", 0),
                ),
            ): json_response(
                {
                    "isLast": True,
                    "maxResults": 50,
                    "startAt": 0,
                    "values": [
                        {
                            "accountId": "acct-1",
                            "emailAddress": "mia@example.com",
                        }
                    ],
                }
            ),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "jira.issue_search_cursor",
            "updated_after": "2026-03-18T00:00:00Z",
            "last_issue_id": "10001",
            "last_issue_key": "PLAT-41",
            "project_keys": ["PLAT"],
            "last_reconciled_at": "2026-03-19T00:00:00+00:00",
        },
    )

    assert result.next_cursor == "2026-03-19T15:00:00Z"
    assert result.next_cursor_state is not None
    assert result.next_cursor_state["kind"] == "jira.issue_search_cursor"
    assert result.next_cursor_state["updated_after"] == "2026-03-19T15:00:00Z"
    assert result.next_cursor_state["last_issue_id"] == "10002"
    assert result.next_cursor_state["last_issue_key"] == "PLAT-42"
    assert result.next_cursor_state["project_keys"] == ["PLAT"]
    assert result.next_cursor_state["cursor_strategy"] == "updated_then_issue_id"
    assert result.next_cursor_state["deletion_strategy"] == "periodic_full_reconcile"
    assert result.next_cursor_state["deletion_reconcile_interval_hours"] == 999999
    assert result.next_cursor_state["last_reconciled_at"] == "2026-03-19T00:00:00+00:00"
    assert result.is_complete_snapshot is False
    assert result.stats["fetched_count"] == 1
    assert result.stats["page_count"] == 1
    assert result.stats["cursor_strategy"] == "updated_then_issue_id"
    assert result.stats["deletion_reconciled"] is False
    assert result.stats["jira_acl_mode"] == "full"
    assert result.stats["jira_acl_unresolved_holder_count"] == 0
    assert result.payloads[0]["key"] == "PLAT-42"
    assert result.payloads[0]["description"] == "Retries should preserve cursor tokens."
    assert result.payloads[0]["comments"][0]["body"] == "Also add audit coverage."
    assert result.payloads[0]["allowed_principal_ids"] == []
    assert result.payloads[0]["jira_acl"]["project_key"] == "PLAT"
    assert result.payloads[0]["jira_acl"]["browse_holders"] == [
        {"type": "group", "value": "group-123", "parameter": "jira-software-users"}
    ]
    assert result.payloads[0]["jira_acl"]["mode"] == "full"
    assert result.raw_documents["jira:PLAT-42"]["key"] == "PLAT-42"
    assert transport.calls[0]["headers"]["Authorization"] == "Bearer jira-token"
    assert transport.calls[0]["headers"]["Content-Type"] == "application/json"
    first_body = cast(bytes, transport.calls[0]["body"])
    assert json.loads(first_body.decode("utf-8")) == {
        "jql": 'project in (PLAT) AND ((updated > "2026-03-18T00:00:00Z") OR (updated = "2026-03-18T00:00:00Z" AND id > 10001)) ORDER BY updated ASC, id ASC',
        "fields": [
            "summary",
            "description",
            "comment",
            "labels",
            "status",
            "issuetype",
            "project",
            "updated",
            "reporter",
            "assignee",
            "security",
        ],
        "maxResults": 50,
    }


def test_jira_fetcher_uses_oauth_api_gateway_for_refresh_token_credentials(monkeypatch) -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={
            "base_url": "https://jira.example.com",
            "project_keys": ["PLAT"],
            "deletion_reconcile_interval_hours": 999999,
        },
        credential_auth_kind="oauth_refresh_token",
        credential_value="refresh-token-123",
    )
    transport = RecordingTransport(
        {
            (
                "POST",
                "https://api.atlassian.com/ex/jira/cloud-123/rest/api/3/search/jql",
                (),
            ): json_response({"isLast": True, "issues": []}),
        }
    )
    monkeypatch.setattr(
        "data_genie_plugin_jira.worker.fetcher.build_jira_oauth_api_base_url",
        lambda **_: "https://api.atlassian.com/ex/jira/cloud-123",
    )
    monkeypatch.setattr(
        "data_genie_plugin_jira.worker.plugin.refresh_jira_access_token",
        lambda **_: SimpleNamespace(access_token="access-token-123"),
    )
    fetcher = DefaultConnectorFetcher(transport=transport)

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state=None,
    )

    assert result.stats["fetched_count"] == 0
    assert transport.calls[0]["url"] == "https://api.atlassian.com/ex/jira/cloud-123/rest/api/3/search/jql"
    assert transport.calls[0]["headers"]["Authorization"] == "Bearer access-token-123"
    first_body = cast(bytes, transport.calls[0]["body"])
    assert json.loads(first_body.decode("utf-8")) == {
        "jql": "project in (PLAT) ORDER BY updated ASC, id ASC",
        "fields": [
            "summary",
            "description",
            "comment",
            "labels",
            "status",
            "issuetype",
            "project",
            "updated",
            "reporter",
            "assignee",
            "security",
        ],
        "maxResults": 50,
    }


def test_jira_fetcher_resolves_issue_security_from_project_roles_and_application_roles() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={
            "base_url": "https://jira.example.com",
            "project_keys": ["PLAT"],
            "deletion_reconcile_interval_hours": 999999,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="env:JIRA_TOKEN",
    )
    transport = RecordingTransport(
        {
            (
                "POST",
                "https://jira.example.com/rest/api/3/search/jql",
                (),
            ): json_response(
                {
                    "isLast": True,
                    "issues": [
                        {
                            "id": "10002",
                            "key": "PLAT-42",
                            "fields": {
                                "summary": "Fix connector retry logic",
                                "description": adf_doc("Retries should preserve cursor tokens."),
                                "comment": {"comments": []},
                                "labels": ["backend"],
                                "status": {"name": "In Progress"},
                                "issuetype": {"name": "Task"},
                                "project": {"key": "PLAT"},
                                "reporter": {
                                    "accountId": "acct-reporter",
                                    "emailAddress": "reporter@example.com",
                                },
                                "assignee": {
                                    "accountId": "acct-assignee",
                                    "emailAddress": "assignee@example.com",
                                },
                                "security": {"id": "sec-1"},
                                "updated": "2026-03-19T15:00:00Z",
                            },
                        }
                    ],
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/PLAT/permissionscheme",
                (),
            ): json_response({"id": 10000}),
            (
                "GET",
                "https://jira.example.com/rest/api/3/permissionscheme/10000/permission",
                (),
            ): json_response(
                {
                    "permissions": [
                        {
                            "permission": "BROWSE_PROJECTS",
                            "holder": {
                                "type": "projectRole",
                                "value": "10360",
                            },
                        },
                        {
                            "permission": "BROWSE_PROJECTS",
                            "holder": {
                                "type": "applicationRole",
                                "parameter": "jira-software",
                            },
                        },
                    ]
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/PLAT/role/10360",
                (),
            ): json_response(
                {
                    "actors": [
                        {
                            "actorUser": {
                                "accountId": "acct-dev",
                            }
                        },
                        {
                            "actorGroup": {
                                "groupId": "group-role",
                                "name": "jira-developers",
                            }
                        },
                    ]
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/user",
                (("accountId", "acct-dev"),),
            ): json_response({"accountId": "acct-dev", "emailAddress": "dev@example.com"}),
            (
                "GET",
                "https://jira.example.com/rest/api/3/group/member",
                (
                    ("groupId", "group-role"),
                    ("includeInactiveUsers", False),
                    ("maxResults", 50),
                    ("startAt", 0),
                ),
            ): json_response(
                {
                    "isLast": True,
                    "maxResults": 50,
                    "startAt": 0,
                    "values": [
                        {
                            "accountId": "acct-group-user",
                            "emailAddress": "group-user@example.com",
                        }
                    ],
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/applicationrole/jira-software",
                (),
            ): json_response(
                {
                    "groupDetails": [
                        {
                            "groupId": "group-app-role",
                            "name": "jira-software-users",
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/group/member",
                (
                    ("groupId", "group-app-role"),
                    ("includeInactiveUsers", False),
                    ("maxResults", 50),
                    ("startAt", 0),
                ),
            ): json_response(
                {
                    "isLast": True,
                    "maxResults": 50,
                    "startAt": 0,
                    "values": [
                        {
                            "accountId": "acct-assignee",
                            "emailAddress": "assignee@example.com",
                        },
                        {
                            "accountId": "acct-other",
                            "emailAddress": "other@example.com",
                        },
                    ],
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/PLAT/issuesecuritylevelscheme",
                (),
            ): json_response({"id": "20000"}),
            (
                "GET",
                "https://jira.example.com/rest/api/3/issuesecurityschemes/20000/members",
                (("issueSecurityLevelId", "sec-1"), ("maxResults", 100), ("startAt", 0)),
            ): json_response(
                {
                    "isLast": True,
                    "maxResults": 100,
                    "startAt": 0,
                    "values": [
                        {
                            "holder": {
                                "type": "assignee",
                            }
                        },
                        {
                            "holder": {
                                "type": "group",
                                "value": "group-role",
                                "parameter": "jira-developers",
                            }
                        },
                    ],
                }
            ),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )

    result = fetcher.fetch(connector, cursor_token=None, cursor_state=None)

    assert result.payloads[0]["allowed_principal_ids"] == []
    assert result.payloads[0]["jira_acl"]["issue_security_level_id"] == "sec-1"
    assert result.payloads[0]["jira_acl"]["assignee_account_id"] == "acct-assignee"
    assert result.payloads[0]["jira_acl"]["reporter_account_id"] == "acct-reporter"
    assert result.payloads[0]["jira_acl"]["mode"] == "full"
    assert result.payloads[0]["jira_acl"]["browse_holders"] == [
        {
            "type": "projectRole",
            "value": "10360",
            "group_ids": ["group-role"],
            "user_account_ids": ["acct-dev"],
        },
        {
            "type": "applicationRole",
            "value": "jira-software",
            "group_ids": ["group-app-role"],
        },
    ]


def test_jira_fetcher_serializes_project_role_account_ids_without_visible_emails() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={
            "base_url": "https://jira.example.com",
            "project_keys": ["PLAT"],
            "deletion_reconcile_interval_hours": 999999,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="env:JIRA_TOKEN",
    )
    transport = RecordingTransport(
        {
            (
                "POST",
                "https://jira.example.com/rest/api/3/search/jql",
                (),
            ): json_response(
                {
                    "isLast": True,
                    "issues": [
                        {
                            "id": "10002",
                            "key": "PLAT-42",
                            "fields": {
                                "summary": "Fix connector retry logic",
                                "description": adf_doc("Retries should preserve cursor tokens."),
                                "comment": {"comments": []},
                                "labels": ["backend"],
                                "status": {"name": "In Progress"},
                                "issuetype": {"name": "Task"},
                                "project": {"key": "PLAT"},
                                "updated": "2026-03-19T15:00:00Z",
                            },
                        }
                    ],
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/PLAT/permissionscheme",
                (),
            ): json_response({"id": 10000}),
            (
                "GET",
                "https://jira.example.com/rest/api/3/permissionscheme/10000/permission",
                (),
            ): json_response(
                {
                    "permissions": [
                        {
                            "permission": "BROWSE_PROJECTS",
                            "holder": {
                                "type": "projectRole",
                                "value": "10360",
                            },
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/PLAT/role/10360",
                (),
            ): json_response(
                {
                    "actors": [
                        {
                            "actorUser": {
                                "accountId": "acct-hidden",
                            }
                        },
                        {
                            "actorGroup": {
                                "groupId": "group-role",
                                "name": "jira-developers",
                            }
                        },
                    ]
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/user",
                (("accountId", "acct-hidden"),),
            ): json_response({"accountId": "acct-hidden", "displayName": "Hidden User"}),
            (
                "GET",
                "https://jira.example.com/rest/api/3/group/member",
                (
                    ("groupId", "group-role"),
                    ("includeInactiveUsers", False),
                    ("maxResults", 50),
                    ("startAt", 0),
                ),
            ): json_response(
                {
                    "isLast": True,
                    "maxResults": 50,
                    "startAt": 0,
                    "values": [
                        {
                            "accountId": "acct-group-user",
                            "emailAddress": "group-user@example.com",
                        }
                    ],
                }
            ),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )

    result = fetcher.fetch(connector, cursor_token=None, cursor_state=None)

    assert result.payloads[0]["allowed_principal_ids"] == []
    assert result.stats["jira_acl_mode"] == "full"
    assert result.stats["jira_acl_unresolved_holder_count"] == 0
    assert result.stats["jira_acl_unresolved_holder_types"] == []
    assert result.payloads[0]["jira_acl"]["is_complete"] is True
    assert result.payloads[0]["jira_acl"]["unresolved_holder_types"] == []
    assert result.payloads[0]["jira_acl"]["browse_holders"] == [
        {
            "type": "projectRole",
            "value": "10360",
            "group_ids": ["group-role"],
            "user_account_ids": ["acct-hidden"],
        }
    ]


def test_jira_fetcher_skips_unmappable_browse_project_role_when_another_browse_grant_resolves() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={
            "base_url": "https://jira.example.com",
            "project_keys": ["JHP"],
            "deletion_reconcile_interval_hours": 999999,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="env:JIRA_TOKEN",
    )
    transport = RecordingTransport(
        {
            (
                "POST",
                "https://jira.example.com/rest/api/3/search/jql",
                (),
            ): json_response(
                {
                    "isLast": True,
                    "issues": [
                        {
                            "id": "20001",
                            "key": "JHP-1",
                            "fields": {
                                "summary": "Role plus group browse grants",
                                "project": {"key": "JHP"},
                                "updated": "2026-03-19T15:00:00Z",
                            },
                        }
                    ],
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/JHP/permissionscheme",
                (),
            ): json_response({"id": 10000}),
            (
                "GET",
                "https://jira.example.com/rest/api/3/permissionscheme/10000/permission",
                (),
            ): json_response(
                {
                    "permissions": [
                        {
                            "permission": "BROWSE_PROJECTS",
                            "holder": {
                                "type": "projectRole",
                                "value": "10215",
                            },
                        },
                        {
                            "permission": "BROWSE_PROJECTS",
                            "holder": {
                                "type": "group",
                                "value": "group-jhp-users",
                                "parameter": "jhp-users",
                            },
                        },
                    ]
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/JHP/role/10215",
                (),
            ): json_response(
                {
                    "actors": [
                        {
                            "actorUser": {
                                "accountId": "acct-hidden",
                            }
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/user",
                (("accountId", "acct-hidden"),),
            ): json_response({"accountId": "acct-hidden", "displayName": "Hidden User"}),
            (
                "GET",
                "https://jira.example.com/rest/api/3/group/member",
                (
                    ("groupId", "group-jhp-users"),
                    ("includeInactiveUsers", False),
                    ("maxResults", 50),
                    ("startAt", 0),
                ),
            ): json_response(
                {
                    "isLast": True,
                    "maxResults": 50,
                    "startAt": 0,
                    "values": [
                        {
                            "accountId": "acct-visible",
                            "emailAddress": "visible@example.com",
                        }
                    ],
                }
            ),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )

    result = fetcher.fetch(connector, cursor_token=None, cursor_state=None)

    assert result.payloads[0]["allowed_principal_ids"] == []
    assert result.payloads[0]["jira_acl"]["browse_holders"] == [
        {
            "type": "projectRole",
            "value": "10215",
            "user_account_ids": ["acct-hidden"],
        },
        {
            "type": "group",
            "value": "group-jhp-users",
            "parameter": "jhp-users",
        },
    ]


def test_google_drive_fetcher_downloads_text_permissions_and_advances_cursor() -> None:
    connector = build_google_drive_connector(
        folder_ids=["folder-123"],
        extra_config={"default_allowed_principal_ids": ["group:platform"]},
    )
    transport = RecordingTransport(
        build_drive_listing_entry(
            {
                "id": "file-123",
                "name": "Connector rollout plan",
                "mimeType": "application/vnd.google-apps.document",
                "modifiedTime": "2026-03-19T14:30:00Z",
                "webViewLink": "https://drive.google.com/file-123",
                "driveId": "drive-001",
                "parents": ["folder-123"],
                "owners": [{"displayName": "Alex Example"}],
            }
        )
        | build_drive_name_entry()
        | build_drive_folder_entry()
        | build_drive_export_entry(file_id="file-123", body=b"Ship the ingestion milestone.")
        | build_drive_permissions_entry(
            file_id="file-123",
            response=json_response(
                {
                    "permissions": [
                        {"type": "group", "emailAddress": "platform@example.com"},
                        {"type": "user", "emailAddress": "alex@example.com"},
                    ]
                }
            ),
        )
    )
    fetcher = build_google_drive_fetcher(transport)

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state=build_google_drive_modified_time_cursor_state(folder_ids=["folder-123"]),
    )

    assert result.next_cursor == "2026-03-19T14:30:00Z"
    assert result.next_cursor_state == {
        "kind": "google_drive.modified_time",
        "modified_time_after": "2026-03-19T14:30:00Z",
        "drive_id": "drive-001",
        "folder_ids": ["folder-123"],
    }
    assert result.is_complete_snapshot is False
    assert result.stats["fetched_count"] == 1
    assert result.stats["exported_text_count"] == 1
    assert result.stats["page_count"] == 1
    assert result.payloads[0]["id"] == "file-123"
    assert result.payloads[0]["path"] == ["Platform Shared Drive", "Roadmaps"]
    assert result.payloads[0]["parent_ids"] == ["folder-123"]
    assert result.payloads[0]["text_content"] == "Ship the ingestion milestone."
    assert result.payloads[0]["owners"] == ["Alex Example"]
    assert result.payloads[0]["allowed_principal_ids"] == (
        "group:platform@example.com",
        "user:alex@example.com",
        "group:platform",
    )
    assert transport.calls[0]["headers"]["Authorization"] == f"Bearer {GOOGLE_DRIVE_OAUTH_SECRET_VALUE}"


def test_google_drive_fetcher_uses_inline_permissions_from_listing_payload() -> None:
    connector = build_google_drive_connector(
        folder_ids=["folder-123"],
        extra_config={"default_allowed_principal_ids": ["group:platform"]},
    )
    transport = RecordingTransport(
        build_drive_listing_entry(
            {
                "id": "file-123",
                "name": "Connector rollout plan",
                "mimeType": "application/vnd.google-apps.document",
                "modifiedTime": "2026-03-19T14:30:00Z",
                "webViewLink": "https://drive.google.com/file-123",
                "driveId": "drive-001",
                "parents": ["folder-123"],
                "owners": [{"displayName": "Alex Example"}],
                "permissions": [
                    {"type": "group", "emailAddress": "platform@example.com"},
                    {"type": "user", "emailAddress": "alex@example.com"},
                ],
            }
        )
        | build_drive_name_entry()
        | build_drive_folder_entry()
        | build_drive_export_entry(file_id="file-123", body=b"Ship the ingestion milestone.")
    )
    fetcher = build_google_drive_fetcher(transport)

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state=build_google_drive_modified_time_cursor_state(folder_ids=["folder-123"]),
    )

    assert result.payloads[0]["allowed_principal_ids"] == (
        "group:platform@example.com",
        "user:alex@example.com",
        "group:platform",
    )


def test_google_drive_fetcher_extracts_pdf_text_for_indexing() -> None:
    connector = build_google_drive_connector(
        name="Payroll Docs",
        folder_ids=["folder-123"],
    )
    transport = RecordingTransport(
        build_drive_listing_entry(
            {
                "id": "pdf-123",
                "name": "202309 LohnSt.pdf",
                "mimeType": "application/pdf",
                "modifiedTime": "2026-03-19T14:30:00Z",
                "webViewLink": "https://drive.google.com/file-123",
                "driveId": "drive-001",
                "parents": ["folder-123"],
                "owners": [{"displayName": "Jonas Blenk"}],
                "permissions": [{"type": "user", "emailAddress": "jonas@example.com"}],
                "size": "1024",
            }
        )
        | build_drive_name_entry("Payroll Shared Drive")
        | build_drive_folder_entry(name="Salary Slips")
        | build_drive_export_entry(file_id="pdf-123", body=b"%PDF-test", mime_type="application/pdf")
    )
    fetcher = build_google_drive_fetcher(transport)
    fake_page = MagicMock()
    fake_page.extract_text.return_value = "Lohnsteuer 2023"
    fake_reader = MagicMock()
    fake_reader.pages = [fake_page]

    with patch("data_genie_plugin_google_drive.worker.client.PdfReader", return_value=fake_reader):
        result = fetcher.fetch(
            connector,
            cursor_token=None,
            cursor_state=build_google_drive_modified_time_cursor_state(folder_ids=["folder-123"]),
        )

    assert result.stats["fetched_count"] == 1
    assert result.stats["exported_text_count"] == 1
    assert result.payloads[0]["mime_type"] == "application/pdf"
    assert result.payloads[0]["text_content"] == "Lohnsteuer 2023"


def test_google_drive_fetcher_marks_pdf_page_extraction_failures_as_text_export_errors() -> None:
    connector = build_google_drive_connector(
        name="Payroll Docs",
        folder_ids=["folder-123"],
    )
    transport = RecordingTransport(
        build_drive_listing_entry(
            {
                "id": "pdf-123",
                "name": "broken.pdf",
                "mimeType": "application/pdf",
                "modifiedTime": "2026-03-19T14:30:00Z",
                "webViewLink": "https://drive.google.com/file-123",
                "driveId": "drive-001",
                "parents": ["folder-123"],
                "owners": [{"displayName": "Jonas Blenk"}],
                "permissions": [{"type": "user", "emailAddress": "jonas@example.com"}],
                "size": "1024",
            }
        )
        | build_drive_name_entry("Payroll Shared Drive")
        | build_drive_folder_entry(name="Salary Slips")
        | build_drive_export_entry(file_id="pdf-123", body=b"%PDF-test", mime_type="application/pdf")
    )
    fetcher = build_google_drive_fetcher(transport)
    fake_page = MagicMock()
    fake_page.extract_text.side_effect = IndexError("list index out of range")
    fake_reader = MagicMock()
    fake_reader.pages = [fake_page]

    with patch("data_genie_plugin_google_drive.worker.client.PdfReader", return_value=fake_reader):
        result = fetcher.fetch(
            connector,
            cursor_token=None,
            cursor_state=build_google_drive_modified_time_cursor_state(folder_ids=["folder-123"]),
        )

    assert result.stats["fetched_count"] == 1
    assert result.stats["exported_text_count"] == 0
    assert result.stats["text_export_error_count"] == 1
    assert result.payloads[0]["mime_type"] == "application/pdf"
    assert result.payloads[0]["text_content"] == ""


def test_google_drive_fetcher_caches_inherited_folder_permissions_within_page() -> None:
    connector = build_google_drive_connector(
        folder_ids=["folder-123"],
        extra_config={"max_parallel_file_requests": 1},
    )
    transport = RecordingTransport(
        build_drive_listing_entry(
            {
                "id": "file-123",
                "name": "Connector rollout plan",
                "mimeType": "application/vnd.google-apps.document",
                "modifiedTime": "2026-03-19T14:30:00Z",
                "webViewLink": "https://drive.google.com/file-123",
                "driveId": "drive-001",
                "parents": ["folder-123"],
                "owners": [{"displayName": "Alex Example"}],
            },
            {
                "id": "file-456",
                "name": "Sync hardening plan",
                "mimeType": "application/vnd.google-apps.document",
                "modifiedTime": "2026-03-19T15:30:00Z",
                "webViewLink": "https://drive.google.com/file-456",
                "driveId": "drive-001",
                "parents": ["folder-123"],
                "owners": [{"displayName": "Alex Example"}],
            },
        )
        | build_drive_name_entry()
        | build_drive_folder_entry()
        | build_drive_export_entry(file_id="file-123", body=b"Ship the ingestion milestone.")
        | build_drive_export_entry(file_id="file-456", body=b"Add inherited ACL cache coverage.")
        | build_drive_permissions_entry(file_id="file-123", response=json_response(drive_permissions()))
        | build_drive_permissions_entry(file_id="file-456", response=json_response(drive_permissions()))
        | build_drive_permissions_entry(
            file_id="folder-123",
            response=json_response(drive_permissions(drive_permission(type_="group", email_address="platform@example.com"))),
        )
    )
    fetcher = build_google_drive_fetcher(transport)

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state=build_google_drive_modified_time_cursor_state(folder_ids=["folder-123"]),
    )

    assert len(result.payloads) == 2
    assert result.payloads[0]["allowed_principal_ids"] == ("group:platform@example.com",)
    assert result.payloads[1]["allowed_principal_ids"] == ("group:platform@example.com",)
    folder_permission_calls = [
        call
        for call in transport.calls
        if call["url"] == "https://www.googleapis.com/drive/v3/files/folder-123/permissions"
    ]
    assert len(folder_permission_calls) == 1


def test_google_drive_fetcher_caches_inherited_folder_permissions_across_pages() -> None:
    connector = build_google_drive_connector(
        folder_ids=["folder-123"],
        extra_config={"max_parallel_file_requests": 1, "page_size": 1},
    )
    transport = RecordingTransport(
        build_drive_listing_entry(
            {
                "id": "file-123",
                "name": "Connector rollout plan",
                "mimeType": "application/vnd.google-apps.document",
                "modifiedTime": "2026-03-19T14:30:00Z",
                "webViewLink": "https://drive.google.com/file-123",
                "driveId": "drive-001",
                "parents": ["folder-123"],
                "owners": [{"displayName": "Alex Example"}],
            },
            page_size=1,
            next_page_token="page-2",
        )
        | build_drive_listing_entry(
            {
                "id": "file-456",
                "name": "Sync hardening plan",
                "mimeType": "application/vnd.google-apps.document",
                "modifiedTime": "2026-03-19T15:30:00Z",
                "webViewLink": "https://drive.google.com/file-456",
                "driveId": "drive-001",
                "parents": ["folder-123"],
                "owners": [{"displayName": "Alex Example"}],
            },
            page_size=1,
            page_token="page-2",
        )
        | build_drive_name_entry()
        | build_drive_folder_entry()
        | build_drive_permissions_entry(file_id="file-123", response=json_response(drive_permissions()))
        | build_drive_permissions_entry(file_id="file-456", response=json_response(drive_permissions()))
        | build_drive_permissions_entry(
            file_id="folder-123",
            response=json_response(drive_permissions(drive_permission(type_="group", email_address="platform@example.com"))),
        )
        | build_drive_export_entry(file_id="file-123", body=b"Ship the ingestion milestone.")
        | build_drive_export_entry(file_id="file-456", body=b"Add inherited ACL cache coverage.")
    )
    fetcher = build_google_drive_fetcher(transport)

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state=build_google_drive_modified_time_cursor_state(folder_ids=["folder-123"]),
    )

    assert len(result.payloads) == 2
    folder_permission_calls = [
        call
        for call in transport.calls
        if call["url"] == "https://www.googleapis.com/drive/v3/files/folder-123/permissions"
    ]
    assert len(folder_permission_calls) == 1


def test_google_drive_fetcher_skips_text_export_when_acl_is_ambiguous() -> None:
    connector = build_google_drive_connector(folder_ids=["folder-123"])
    transport = RecordingTransport(
        build_drive_listing_entry(
            {
                "id": "file-123",
                "name": "Connector rollout plan",
                "mimeType": "application/vnd.google-apps.document",
                "modifiedTime": "2026-03-19T14:30:00Z",
                "webViewLink": "https://drive.google.com/file-123",
                "driveId": "drive-001",
                "parents": ["folder-123"],
                "owners": [{"displayName": "Alex Example"}],
            }
        )
        | build_drive_name_entry()
        | build_drive_folder_entry()
        | build_drive_permissions_entry(
            file_id="file-123",
            response=HttpResponse(
                status_code=403,
                body=b'{"error":{"message":"insufficient permissions"}}',
                content_type="application/json",
            ),
        )
    )
    fetcher = build_google_drive_fetcher(transport)

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state=build_google_drive_modified_time_cursor_state(folder_ids=["folder-123"]),
    )

    assert result.payloads == ()
    assert result.stats["ambiguous_acl_count"] == 1
    assert not any(call["url"].endswith("/export") for call in transport.calls)


def test_google_drive_fetcher_skips_ignored_media_files_from_listing() -> None:
    connector = build_google_drive_connector(
        folder_ids=["folder-123"],
        extra_config={"default_allowed_principal_ids": ["group:platform"]},
    )
    transport = RecordingTransport(
        build_drive_listing_entry(
            {
                "id": "file-image-123",
                "name": "Large diagram",
                "mimeType": "image/png",
                "modifiedTime": "2026-03-19T14:30:00Z",
                "webViewLink": "https://drive.google.com/file-image-123",
                "driveId": "drive-001",
                "parents": ["folder-123"],
                "owners": [{"displayName": "Alex Example"}],
                "permissions": [
                    {"type": "group", "emailAddress": "platform@example.com"},
                ],
            }
        )
        | build_drive_name_entry()
        | build_drive_folder_entry()
    )
    fetcher = build_google_drive_fetcher(transport)

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state=build_google_drive_modified_time_cursor_state(folder_ids=["folder-123"]),
    )

    assert result.payloads == ()
    assert result.removed_external_ids == ()
    assert result.stats["fetched_count"] == 0
    assert result.stats["ignored_mime_count"] == 1
    assert all("/export" not in str(call["url"]) for call in transport.calls)
    assert all("/permissions" not in str(call["url"]) for call in transport.calls)
    assert any(
        GOOGLE_DRIVE_PERMISSION_FIELDS in str(call["query"].get("fields", ""))
        for call in transport.calls
        if call["url"] == "https://www.googleapis.com/drive/v3/files"
    )
    assert not any(call["url"].endswith("/permissions") for call in transport.calls)


def test_google_drive_fetcher_runs_same_page_file_exports_in_parallel() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "max_parallel_file_requests": 2,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = BarrierTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-123",
                            "name": "First doc",
                            "mimeType": "application/vnd.google-apps.document",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://drive.google.com/file-123",
                            "driveId": "drive-001",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                            "permissions": [{"type": "user", "emailAddress": "alex@example.com"}],
                        },
                        {
                            "id": "file-456",
                            "name": "Second doc",
                            "mimeType": "application/vnd.google-apps.document",
                            "modifiedTime": "2026-03-19T15:30:00Z",
                            "webViewLink": "https://drive.google.com/file-456",
                            "driveId": "drive-001",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Sam Example"}],
                            "permissions": [{"type": "user", "emailAddress": "sam@example.com"}],
                        },
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): HttpResponse(status_code=200, body=b"First page", content_type="text/plain"),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-456/export",
                (("mimeType", "text/plain"),),
            ): HttpResponse(status_code=200, body=b"Second page", content_type="text/plain"),
        },
        barrier_urls={
            "https://www.googleapis.com/drive/v3/files/file-123/export",
            "https://www.googleapis.com/drive/v3/files/file-456/export",
        },
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert [payload["id"] for payload in result.payloads] == ["file-123", "file-456"]
    assert [payload["text_content"] for payload in result.payloads] == ["First page", "Second page"]


def test_google_drive_fetcher_logs_file_name_and_path_for_synced_files() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = RecordingTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-123",
                            "name": "Quarterly plan",
                            "mimeType": "application/vnd.google-apps.document",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://drive.google.com/file-123",
                            "driveId": "drive-001",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                            "permissions": [{"type": "user", "emailAddress": "alex@example.com"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): HttpResponse(status_code=200, body=b"Quarterly plan body", content_type="text/plain"),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (
                    ("driveId", "drive-001"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response({"startPageToken": "change-token-2"}),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    log_buffer = StringIO()
    handler = logging.StreamHandler(log_buffer)
    logger = logging.getLogger("data_genie.worker.fetchers")
    handler.setLevel(logging.INFO)
    original_level = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)

    try:
        result = fetcher.fetch(
            connector,
            cursor_token=None,
            cursor_state={
                "kind": "google_drive.modified_time",
                "modified_time_after": "2026-03-18T00:00:00Z",
                "drive_id": "drive-001",
                "folder_ids": ["folder-123"],
            },
        )
    finally:
        logger.removeHandler(handler)
        logger.setLevel(original_level)

    log_output = log_buffer.getvalue()

    assert result.stats["fetched_count"] == 1
    assert "google_drive_file_build_completed" in log_output
    assert "name=Quarterly plan" in log_output
    assert "path=Platform Shared Drive/Roadmaps" in log_output
    assert "full_path=Platform Shared Drive/Roadmaps/Quarterly plan" in log_output


def test_google_drive_fetcher_streaming_keeps_stats_and_debug_totals() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = RecordingTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-123",
                            "name": "Quarterly plan",
                            "mimeType": "application/vnd.google-apps.document",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://drive.google.com/file-123",
                            "driveId": "drive-001",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                            "permissions": [{"type": "user", "emailAddress": "alex@example.com"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): HttpResponse(status_code=200, body=b"Quarterly plan body", content_type="text/plain"),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (
                    ("driveId", "drive-001"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response({"startPageToken": "change-token-2"}),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )
    streamed_batches: list[tuple[tuple[dict[str, object], ...], dict[str, dict[str, object]]]] = []

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
        batch_handler=lambda payloads, raw_documents: streamed_batches.append((payloads, raw_documents)),
    )

    assert result.payloads == ()
    assert result.raw_documents == {}
    assert result.stats["fetched_count"] == 1
    assert len(streamed_batches) == 1
    assert streamed_batches[0][0][0]["id"] == "file-123"


def test_google_drive_fetcher_skips_files_over_max_size_limit() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "max_file_size_mb": 10,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = RecordingTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-large-123",
                            "name": "Large doc",
                            "mimeType": "application/pdf",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://drive.google.com/file-large-123",
                            "driveId": "drive-001",
                            "size": "12582912",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                            "permissions": [{"type": "user", "emailAddress": "alex@example.com"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (
                    ("driveId", "drive-001"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response({"startPageToken": "change-token-2"}),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.payloads == ()
    assert result.stats["fetched_count"] == 0
    assert result.stats["skipped_large_file_count"] == 1
    assert all("/export" not in str(call["url"]) for call in transport.calls)


def test_google_drive_fetcher_skips_large_text_file_when_list_payload_omits_size() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "max_file_size_mb": 10,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = RecordingTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-large-omitted-size",
                            "name": "2022-02-07 localhost.sql",
                            "mimeType": "text/plain",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://drive.google.com/file-large-omitted-size",
                            "driveId": "drive-001",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                            "permissions": [{"type": "user", "emailAddress": "alex@example.com"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Website backup")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-large-omitted-size",
                (
                    ("fields", "id,mimeType,size,quotaBytesUsed"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "id": "file-large-omitted-size",
                    "mimeType": "text/plain",
                    "size": "52428800",
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (
                    ("driveId", "drive-001"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response({"startPageToken": "change-token-2"}),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.payloads == ()
    assert result.stats["fetched_count"] == 0
    assert result.stats["skipped_large_file_count"] == 1
    assert not any(call["query"] == {"alt": "media"} for call in transport.calls if call["url"] == "https://www.googleapis.com/drive/v3/files/file-large-omitted-size")
    assert not any(call["url"].endswith("/export") for call in transport.calls)


def test_google_drive_fetcher_honors_string_max_file_size_limit() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "max_file_size_mb": "10",
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = RecordingTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-large-string-limit",
                            "name": "Large doc",
                            "mimeType": "text/plain",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://drive.google.com/file-large-string-limit",
                            "driveId": "drive-001",
                            "size": "12582912",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                            "permissions": [{"type": "user", "emailAddress": "alex@example.com"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (
                    ("driveId", "drive-001"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response({"startPageToken": "change-token-2"}),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z'".strip("'"),
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.payloads == ()
    assert result.stats["fetched_count"] == 0
    assert result.stats["skipped_large_file_count"] == 1
    assert not any(call["query"] == {"alt": "media"} for call in transport.calls if call["url"] == "https://www.googleapis.com/drive/v3/files/file-large-string-limit")


def test_google_drive_fetcher_uses_default_max_file_size_limit() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = RecordingTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-large-default-limit",
                            "name": "Large doc",
                            "mimeType": "text/plain",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://drive.google.com/file-large-default-limit",
                            "driveId": "drive-001",
                            "size": "12582912",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                            "permissions": [{"type": "user", "emailAddress": "alex@example.com"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (
                    ("driveId", "drive-001"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response({"startPageToken": "change-token-2"}),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.payloads == ()
    assert result.stats["fetched_count"] == 0
    assert result.stats["skipped_large_file_count"] == 1
    assert not any(call["query"] == {"alt": "media"} for call in transport.calls if call["url"] == "https://www.googleapis.com/drive/v3/files/file-large-default-limit")


def test_jira_fetcher_streaming_keeps_fetched_count() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={
            "base_url": "https://jira.example.com",
            "project_keys": ["PLAT"],
            "default_allowed_principal_ids": ["group:platform"],
            "deletion_reconcile_interval_hours": 999999,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="env:JIRA_TOKEN",
    )
    transport = RecordingTransport(
        {
            (
                "POST",
                "https://jira.example.com/rest/api/3/search/jql",
                (),
            ): json_response(
                {
                    "total": 1,
                    "isLast": True,
                    "issues": [
                        {
                            "id": "10002",
                            "key": "PLAT-42",
                            "fields": {
                                "summary": "Fix connector retry logic",
                                "description": adf_doc("Retries should preserve cursor tokens."),
                                "comment": {"comments": []},
                                "labels": ["backend"],
                                "status": {"name": "In Progress"},
                                "issuetype": {"name": "Task"},
                                "project": {"key": "PLAT"},
                                "reporter": {
                                    "accountId": "acct-1",
                                    "emailAddress": "mia@example.com",
                                },
                                "updated": "2026-03-19T15:00:00Z",
                            },
                        }
                    ],
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/PLAT/permissionscheme",
                (),
            ): json_response({"id": 10000}),
            (
                "GET",
                "https://jira.example.com/rest/api/3/permissionscheme/10000/permission",
                (),
            ): json_response(
                {
                    "permissions": [
                        {
                            "permission": "BROWSE_PROJECTS",
                            "holder": {
                                "type": "group",
                                "parameter": "jira-software-users",
                                "value": "group-123",
                            },
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/group/member",
                (
                    ("groupId", "group-123"),
                    ("includeInactiveUsers", False),
                    ("maxResults", 50),
                    ("startAt", 0),
                ),
            ): json_response(
                {
                    "isLast": True,
                    "maxResults": 50,
                    "startAt": 0,
                    "values": [
                        {
                            "accountId": "acct-1",
                            "emailAddress": "mia@example.com",
                        }
                    ],
                }
            ),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )
    streamed_batches: list[tuple[tuple[dict[str, object], ...], dict[str, dict[str, object]]]] = []

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state=None,
        batch_handler=lambda payloads, raw_documents: streamed_batches.append((payloads, raw_documents)),
    )

    assert result.payloads == ()
    assert result.raw_documents == {}
    assert result.stats["fetched_count"] == 1
    assert len(streamed_batches) == 1
    assert streamed_batches[0][0][0]["key"] == "PLAT-42"
    assert streamed_batches[0][0][0]["allowed_principal_ids"] == []


def test_google_drive_fetcher_retries_listing_without_inline_permissions_after_invalid_value() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = ExactSequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress),size,quotaBytesUsed,permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                HttpResponse(
                    status_code=400,
                    body=b'{"error":{"message":"Invalid Value"}}',
                    content_type="application/json",
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress),size,quotaBytesUsed),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "files": [
                            {
                                "id": "file-123",
                                "name": "Connector rollout plan",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-03-19T14:30:00Z",
                                "webViewLink": "https://drive.google.com/file-123",
                                "driveId": "drive-001",
                                "parents": ["folder-123"],
                                "owners": [{"displayName": "Alex Example"}],
                            }
                        ]
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"Ship the ingestion milestone.", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    (
                        "fields",
                        "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))",
                    ),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions(drive_permission(type_="user", email_address="alex@example.com")))],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"projects/test/secrets/google-drive-oauth": "drive-token"}),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.payloads[0]["allowed_principal_ids"] == ("user:alex@example.com",)
    file_list_calls = [call for call in transport.calls if call["url"] == "https://www.googleapis.com/drive/v3/files"]
    assert len(file_list_calls) == 2
    first_query = cast(dict[str, object], file_list_calls[0]["query"])
    second_query = cast(dict[str, object], file_list_calls[1]["query"])
    assert GOOGLE_DRIVE_PERMISSION_FIELDS in str(first_query["fields"])
    assert GOOGLE_DRIVE_PERMISSION_FIELDS not in str(second_query["fields"])


def test_google_drive_fetcher_retries_changes_without_inline_permissions_after_invalid_value() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = ExactSequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes",
                (
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress),size,quotaBytesUsed,permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role)))),nextPageToken,newStartPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("includeRemoved", "true"),
                    ("pageSize", 50),
                    ("pageToken", "change-token-1"),
                    ("restrictToMyDrive", "false"),
                    ("spaces", "drive"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                HttpResponse(
                    status_code=400,
                    body=b'{"error":{"message":"Invalid Value"}}',
                    content_type="application/json",
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes",
                (
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress),size,quotaBytesUsed)),nextPageToken,newStartPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("includeRemoved", "true"),
                    ("pageSize", 50),
                    ("pageToken", "change-token-1"),
                    ("restrictToMyDrive", "false"),
                    ("spaces", "drive"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "changes": [
                            {
                                "fileId": "file-123",
                                "removed": False,
                                "file": {
                                    "id": "file-123",
                                    "name": "Connector rollout plan",
                                    "mimeType": "application/vnd.google-apps.document",
                                    "modifiedTime": "2026-03-19T14:30:00Z",
                                    "webViewLink": "https://drive.google.com/file-123",
                                    "driveId": "drive-001",
                                    "parents": ["folder-123"],
                                    "owners": [{"displayName": "Alex Example"}],
                                },
                            }
                        ],
                        "newStartPageToken": "change-token-2",
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"Ship the ingestion milestone.", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    (
                        "fields",
                        "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))",
                    ),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions(drive_permission(type_="user", email_address="alex@example.com")))],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"projects/test/secrets/google-drive-oauth": "drive-token"}),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.change_token",
            "start_page_token": "change-token-1",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.payloads[0]["allowed_principal_ids"] == ("user:alex@example.com",)
    change_calls = [call for call in transport.calls if call["url"] == "https://www.googleapis.com/drive/v3/changes"]
    assert len(change_calls) == 2
    first_query = cast(dict[str, object], change_calls[0]["query"])
    second_query = cast(dict[str, object], change_calls[1]["query"])
    assert GOOGLE_DRIVE_PERMISSION_FIELDS in str(first_query["fields"])
    assert GOOGLE_DRIVE_PERMISSION_FIELDS not in str(second_query["fields"])


def test_google_drive_fetcher_simplifies_listing_query_after_repeated_invalid_value() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = ExactSequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress),size,quotaBytesUsed,permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): [HttpResponse(status_code=400, body=b'{"error":{"message":"Invalid Value"}}', content_type="application/json")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress),size,quotaBytesUsed),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): [HttpResponse(status_code=400, body=b'{"error":{"message":"Invalid Value"}}', content_type="application/json")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress),size,quotaBytesUsed),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "files": [
                            {
                                "id": "file-123",
                                "name": "Connector rollout plan",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-03-19T14:30:00Z",
                                "webViewLink": "https://drive.google.com/file-123",
                                "driveId": "drive-001",
                                "parents": ["folder-123"],
                                "owners": [{"displayName": "Alex Example"}],
                            }
                        ]
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"Ship the ingestion milestone.", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    (
                        "fields",
                        "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))",
                    ),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions(drive_permission(type_="user", email_address="alex@example.com")))],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"projects/test/secrets/google-drive-oauth": "drive-token"}),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.payloads[0]["allowed_principal_ids"] == ("user:alex@example.com",)
    file_list_calls = [call for call in transport.calls if call["url"] == "https://www.googleapis.com/drive/v3/files"]
    assert len(file_list_calls) == 3
    third_query = cast(dict[str, object], file_list_calls[2]["query"])
    assert third_query["q"] == "trashed = false"
    assert "orderBy" not in third_query


def test_google_drive_fetcher_preserves_degraded_listing_query_mode_across_pages() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "folder_ids": ["folder-123"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = ExactSequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress),size,quotaBytesUsed,permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "'folder-123' in parents and trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): [HttpResponse(status_code=400, body=b'{"error":{"message":"Invalid Value"}}', content_type="application/json")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress),size,quotaBytesUsed),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "'folder-123' in parents and trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): [HttpResponse(status_code=400, body=b'{"error":{"message":"Invalid Value"}}', content_type="application/json")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress),size,quotaBytesUsed),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "'folder-123' in parents and trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "files": [
                            {
                                "id": "file-123",
                                "name": "First doc",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-03-19T14:30:00Z",
                                "webViewLink": "https://drive.google.com/file-123",
                                "parents": ["folder-123"],
                                "owners": [{"displayName": "Alex Example"}],
                            }
                        ],
                        "nextPageToken": "page-token-2",
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress),size,quotaBytesUsed),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("pageSize", 50),
                    ("pageToken", "page-token-2"),
                    ("q", "'folder-123' in parents and trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "files": [
                            {
                                "id": "file-456",
                                "name": "Second doc",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-03-19T15:30:00Z",
                                "webViewLink": "https://drive.google.com/file-456",
                                "parents": ["folder-123"],
                                "owners": [{"displayName": "Sam Example"}],
                            }
                        ]
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"First page", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-456/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"Second page", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    (
                        "fields",
                        "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))",
                    ),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions(drive_permission(type_="user", email_address="alex@example.com")))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-456/permissions",
                (
                    (
                        "fields",
                        "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))",
                    ),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions(drive_permission(type_="user", email_address="sam@example.com")))],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"projects/test/secrets/google-drive-oauth": "drive-token"}),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_scope": "user_drive",
            "folder_ids": ["folder-123"],
        },
    )

    assert [payload["id"] for payload in result.payloads] == ["file-123", "file-456"]
    file_list_calls = [call for call in transport.calls if call["url"] == "https://www.googleapis.com/drive/v3/files"]
    assert len(file_list_calls) == 4
    third_query = cast(dict[str, object], file_list_calls[2]["query"])
    fourth_query = cast(dict[str, object], file_list_calls[3]["query"])
    assert third_query["q"] == "'folder-123' in parents and trashed = false"
    assert fourth_query["q"] == "'folder-123' in parents and trashed = false"
    assert "orderBy" not in third_query
    assert "orderBy" not in fourth_query


def test_google_drive_fetcher_keeps_document_when_text_export_times_out() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
            "request_timeout_seconds": 10,
            "max_retries": 1,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "files": [
                            {
                                "id": "file-123",
                                "name": "Connector rollout plan",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-03-19T14:30:00Z",
                                "webViewLink": "https://drive.google.com/file-123",
                                "driveId": "drive-001",
                                "parents": ["folder-123"],
                                "owners": [{"displayName": "Alex Example"}],
                            }
                        ]
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): [
                TimeoutError("The read operation timed out"),
                TimeoutError("The read operation timed out"),
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "permissions": [
                            {"type": "group", "emailAddress": "platform@example.com"},
                            {"type": "user", "emailAddress": "alex@example.com"},
                        ]
                    }
                )
            ],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
        sleep_fn=lambda _seconds: None,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.is_complete_snapshot is False
    assert result.stats["fetched_count"] == 1
    assert result.stats["exported_text_count"] == 0
    assert result.stats["text_export_error_count"] == 1
    assert result.payloads[0]["id"] == "file-123"
    assert result.payloads[0]["text_content"] == ""
    assert result.payloads[0]["allowed_principal_ids"] == (
        "group:platform@example.com",
        "user:alex@example.com",
        "group:platform",
    )


def test_google_drive_fetcher_downloads_google_sheet_values() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Sheets",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = RecordingTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "sheet-123",
                            "name": "JobelHome Report 2026",
                            "mimeType": "application/vnd.google-apps.spreadsheet",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://docs.google.com/spreadsheets/d/sheet-123/edit",
                            "driveId": "drive-001",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Reports")),
            (
                "GET",
                "https://sheets.googleapis.com/v4/spreadsheets/sheet-123",
                (("fields", "sheets.properties(title,index)"),),
            ): json_response(
                {
                    "sheets": [
                        {"properties": {"title": "Summary", "index": 0}},
                        {"properties": {"title": "2026 Q1", "index": 1}},
                    ]
                }
            ),
            (
                "GET",
                "https://sheets.googleapis.com/v4/spreadsheets/sheet-123/values:batchGet",
                (
                    ("majorDimension", "ROWS"),
                    ("ranges", ("'Summary'", "'2026 Q1'")),
                ),
            ): json_response(
                {
                    "valueRanges": [
                        {
                            "range": "Summary!A1:B2",
                            "values": [["Metric", "Value"], ["Revenue", "120000"]],
                        },
                        {
                            "range": "'2026 Q1'!A1:B2",
                            "values": [["Month", "Hours"], ["January", "640"]],
                        },
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/sheet-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "permissions": [
                        {"type": "group", "emailAddress": "platform@example.com"},
                    ]
                }
            ),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.stats["fetched_count"] == 1
    assert result.stats["exported_text_count"] == 1
    assert result.payloads[0]["id"] == "sheet-123"
    assert result.payloads[0]["text_content"] == (
        "Sheet: Summary\n"
        "Metric | Value\n"
        "Revenue | 120000\n\n"
        "Sheet: 2026 Q1\n"
        "Month | Hours\n"
        "January | 640"
    )
    assert result.payloads[0]["allowed_principal_ids"] == (
        "group:platform@example.com",
        "group:platform",
    )


def test_google_drive_fetcher_falls_back_to_drive_export_for_spreadsheets_without_sheets_scope() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = RecordingTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "sheet-123",
                            "name": "Ops KPI Board",
                            "mimeType": "application/vnd.google-apps.spreadsheet",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://docs.google.com/spreadsheets/d/sheet-123/edit",
                            "driveId": "drive-001",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Reports")),
            (
                "GET",
                "https://sheets.googleapis.com/v4/spreadsheets/sheet-123",
                (("fields", "sheets.properties(title,index)"),),
            ): HttpResponse(
                status_code=403,
                body=b'{"error":{"message":"Request had insufficient authentication scopes."}}',
                content_type="application/json",
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/sheet-123/export",
                (("mimeType", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),),
            ): HttpResponse(
                status_code=200,
                body=build_xlsx_export(
                    {
                        "Summary": [["Metric", "Value"], ["Revenue", "120000"]],
                        "2026 Q1": [["Month", "Hours"], ["January", "640"]],
                    }
                ),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/sheet-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "permissions": [
                        {"type": "group", "emailAddress": "platform@example.com"},
                    ]
                }
            ),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.stats["fetched_count"] == 1
    assert result.stats["exported_text_count"] == 1
    assert result.payloads[0]["text_content"] == (
        "Sheet: Summary\n"
        "Metric | Value\n"
        "Revenue | 120000\n\n"
        "Sheet: 2026 Q1\n"
        "Month | Hours\n"
        "January | 640"
    )


def test_google_drive_fetcher_supports_my_drive_folder_scope_without_shared_drive_id() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = RecordingTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType,driveId"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "'folder-123' in parents and trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response({"files": []}),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (("supportsAllDrives", "true"),),
            ): json_response({"startPageToken": "drive-token-17"}),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state=None,
    )

    assert result.next_cursor_state == {
        "kind": "google_drive.change_token",
        "start_page_token": "drive-token-17",
        "drive_scope": "user_drive",
        "folder_ids": ["folder-123"],
    }
    assert "driveId" not in transport.calls[1]["query"]
    assert transport.calls[1]["query"]["q"] == "'folder-123' in parents and trashed = false"


def test_google_drive_fetcher_uses_folder_scoped_listing_context_when_parent_metadata_is_missing() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="My Drive Docs",
        status="active",
        config_json={
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType,driveId"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "'folder-123' in parents and trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "files": [
                            {
                                "id": "file-123",
                                "name": "Folder scoped doc",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-03-19T14:30:00Z",
                                "webViewLink": "https://drive.google.com/file-123",
                                "owners": [{"displayName": "Alex Example"}],
                            }
                        ]
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"Scoped content", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions())],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (("supportsAllDrives", "true"),),
            ): [json_response({"startPageToken": "drive-token-17"})],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state=None,
    )

    assert [payload["id"] for payload in result.payloads] == ["file-123"]
    assert result.payloads[0]["parent_ids"] == ["folder-123"]
    assert result.payloads[0]["path"] == ["Roadmaps"]
    assert result.stats["ambiguous_scope_count"] == 0
    assert result.stats["fetched_count"] == 1


def test_google_drive_fetcher_lists_multiple_user_drive_folders_concurrently() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="My Drive Docs",
        status="active",
        config_json={
            "folder_ids": ["folder-123", "folder-456"],
            "max_parallel_file_requests": 2,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = BarrierTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType,driveId"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-456",
                (
                    ("fields", "id,name,parents,mimeType,driveId"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-456", name="Specs")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-456",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-456", name="Specs")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "'folder-123' in parents and trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-123",
                            "name": "Folder scoped doc",
                            "mimeType": "application/vnd.google-apps.document",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://drive.google.com/file-123",
                            "owners": [{"displayName": "Alex Example"}],
                            "permissions": [{"type": "user", "emailAddress": "alex@example.com"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "'folder-456' in parents and trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-456",
                            "name": "Spec doc",
                            "mimeType": "application/vnd.google-apps.document",
                            "modifiedTime": "2026-03-19T15:30:00Z",
                            "webViewLink": "https://drive.google.com/file-456",
                            "owners": [{"displayName": "Sam Example"}],
                            "permissions": [{"type": "user", "emailAddress": "sam@example.com"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): HttpResponse(status_code=200, body=b"Scoped content", content_type="text/plain"),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-456/export",
                (("mimeType", "text/plain"),),
            ): HttpResponse(status_code=200, body=b"Spec content", content_type="text/plain"),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (("supportsAllDrives", "true"),),
            ): json_response({"startPageToken": "drive-token-17"}),
        },
        barrier_urls={"https://www.googleapis.com/drive/v3/files"},
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state=None,
    )

    assert len(result.payloads) == 2
    assert sorted(payload["id"] for payload in result.payloads) == ["file-123", "file-456"]


def test_google_drive_fetcher_exchanges_service_account_credentials() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "delegated_user_email": "drive-bot@example.com",
        },
        credential_auth_kind="service_account",
        credential_secret_ref="projects/test/secrets/google-drive-service-account",
    )
    transport = RecordingTransport(
        {
            (
                "POST",
                "https://oauth2.googleapis.com/token",
                (),
            ): json_response({"access_token": "minted-drive-token", "token_type": "Bearer", "expires_in": 3600}),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-123",
                            "name": "Connector rollout plan",
                            "mimeType": "application/vnd.google-apps.document",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://drive.google.com/file-123",
                            "driveId": "drive-001",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): HttpResponse(status_code=200, body=b"Ship the ingestion milestone.", content_type="text/plain"),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_permissions(drive_permission(type_="user", email_address="alex@example.com"))),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {
                "projects/test/secrets/google-drive-service-account": json.dumps(
                    {
                        "client_email": "drive-service@example.iam.gserviceaccount.com",
                        "private_key": TEST_SERVICE_ACCOUNT_PRIVATE_KEY,
                        "token_uri": "https://oauth2.googleapis.com/token",
                    }
                )
            }
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    token_request = transport.calls[0]
    assert token_request["method"] == "POST"
    assert token_request["headers"]["Content-Type"] == "application/x-www-form-urlencoded"
    token_body = parse_qs((token_request["body"] or b"").decode("utf-8"))
    assert token_body["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"]
    claims = jwt.decode(
        token_body["assertion"][0],
        options={"verify_signature": False, "verify_aud": False},
        algorithms=["RS256"],
    )
    assert claims["iss"] == "drive-service@example.iam.gserviceaccount.com"
    assert claims["scope"] == (
        "https://www.googleapis.com/auth/drive.readonly "
        "https://www.googleapis.com/auth/spreadsheets.readonly"
    )
    assert claims["sub"] == "drive-bot@example.com"
    assert transport.calls[1]["headers"]["Authorization"] == "Bearer minted-drive-token"
    assert result.payloads[0]["allowed_principal_ids"] == ("user:alex@example.com",)


def test_google_drive_fetcher_recovers_inherited_acl_from_parent_folder_permissions() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = RecordingTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-123",
                            "name": "Connector rollout plan",
                            "mimeType": "application/vnd.google-apps.document",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://drive.google.com/file-123",
                            "driveId": "drive-001",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): HttpResponse(status_code=200, body=b"Ship the ingestion milestone.", content_type="text/plain"),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    (
                        "fields",
                        "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))",
                    ),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_permissions()),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123/permissions",
                (
                    (
                        "fields",
                        "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))",
                    ),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "permissions": [
                        {"type": "group", "emailAddress": "platform@example.com", "role": "organizer"},
                        {"type": "domain", "domain": "example.com", "role": "reader"},
                    ]
                }
            ),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.stats["fetched_count"] == 1
    assert result.payloads[0]["allowed_principal_ids"] == (
        "group:platform@example.com",
        "group:domain:example.com",
    )


def test_google_drive_fetcher_recovers_inherited_acl_from_shared_drive_root_permissions() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = RecordingTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false and modifiedTime >= '2026-03-18T00:00:00Z'"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-123",
                            "name": "Connector rollout plan",
                            "mimeType": "application/vnd.google-apps.document",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://drive.google.com/file-123",
                            "driveId": "drive-001",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): HttpResponse(status_code=200, body=b"Ship the ingestion milestone.", content_type="text/plain"),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    (
                        "fields",
                        "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))",
                    ),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_permissions()),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123/permissions",
                (
                    (
                        "fields",
                        "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))",
                    ),
                    ("supportsAllDrives", "true"),
                ),
            ): HttpResponse(status_code=404, body=b'{"error":{"message":"not found"}}', content_type="application/json"),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/drive-001/permissions",
                (
                    (
                        "fields",
                        "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))",
                    ),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "permissions": [
                        {"type": "group", "emailAddress": "drive-ops@example.com", "role": "organizer"},
                    ]
                }
            ),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.modified_time",
            "modified_time_after": "2026-03-18T00:00:00Z",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.stats["fetched_count"] == 1
    assert result.payloads[0]["allowed_principal_ids"] == ("group:drive-ops@example.com",)


def test_jira_fetcher_reconciles_deletions_with_periodic_full_snapshot() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={
            "base_url": "https://jira.example.com",
            "project_keys": ["PLAT"],
            "default_allowed_principal_ids": ["group:platform"],
            "deletion_reconcile_interval_hours": 24,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="env:JIRA_TOKEN",
    )
    transport = RecordingTransport(
        {
            (
                "POST",
                "https://jira.example.com/rest/api/3/search/jql",
                (),
            ): json_response(
                {
                    "total": 1,
                    "isLast": True,
                    "issues": [
                        {
                            "id": "10003",
                            "key": "PLAT-43",
                            "fields": {
                                "summary": "Run a deletion reconcile",
                                "project": {"key": "PLAT"},
                                "updated": "2026-03-20T10:00:00Z",
                            },
                        }
                    ],
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/PLAT/permissionscheme",
                (),
            ): json_response({"id": 10000}),
            (
                "GET",
                "https://jira.example.com/rest/api/3/permissionscheme/10000/permission",
                (),
            ): json_response(
                {
                    "permissions": [
                        {
                            "permission": "BROWSE_PROJECTS",
                            "holder": {
                                "type": "group",
                                "parameter": "jira-software-users",
                                "value": "group-123",
                            },
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://jira.example.com/rest/api/3/group/member",
                (
                    ("groupId", "group-123"),
                    ("includeInactiveUsers", False),
                    ("maxResults", 50),
                    ("startAt", 0),
                ),
            ): json_response(
                {
                    "isLast": True,
                    "maxResults": 50,
                    "startAt": 0,
                    "values": [
                        {
                            "accountId": "acct-1",
                            "emailAddress": "mia@example.com",
                        }
                    ],
                }
            ),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "jira.issue_search_cursor",
            "updated_after": "2026-03-19T12:00:00Z",
            "last_issue_id": "10002",
            "last_issue_key": "PLAT-42",
            "project_keys": ["PLAT"],
            "last_reconciled_at": "2026-03-18T00:00:00+00:00",
        },
    )

    assert result.is_complete_snapshot is True
    assert result.stats["deletion_reconciled"] is True
    assert result.stats["deletion_strategy"] == "periodic_full_reconcile"
    assert result.stats["deletion_reconcile_reason"] == "interval_elapsed"
    first_body = cast(bytes, transport.calls[0]["body"])
    assert json.loads(first_body.decode("utf-8"))["jql"] == "project in (PLAT) ORDER BY updated ASC, id ASC"


def test_jira_fetcher_reconciles_when_project_scope_changes() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={
            "base_url": "https://jira.example.com",
            "project_keys": ["PLAT", "OPS"],
            "deletion_reconcile_interval_hours": 999999,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="env:JIRA_TOKEN",
    )
    transport = RecordingTransport(
        {
            (
                "POST",
                "https://jira.example.com/rest/api/3/search/jql",
                (),
            ): json_response({"total": 0, "isLast": True, "issues": []}),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "jira.issue_search_cursor",
            "updated_after": "2026-03-19T12:00:00Z",
            "last_issue_id": "10002",
            "last_issue_key": "PLAT-42",
            "project_keys": ["PLAT"],
            "last_reconciled_at": "2026-03-20T00:00:00+00:00",
        },
    )

    assert result.is_complete_snapshot is True
    assert result.stats["deletion_reconciled"] is True
    assert result.stats["deletion_reconcile_reason"] == "project_scope_changed"
    next_cursor_state = cast(dict[str, object], result.next_cursor_state)
    assert next_cursor_state["project_keys"] == ["PLAT", "OPS"]
    first_body = cast(bytes, transport.calls[0]["body"])
    assert json.loads(first_body.decode("utf-8"))["jql"] == "project in (PLAT, OPS) ORDER BY updated ASC, id ASC"


def test_jira_fetcher_paginates_full_snapshot_runs() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={
            "base_url": "https://jira.example.com",
            "project_keys": ["PLAT"],
            "default_allowed_principal_ids": ["group:platform"],
            "page_size": 1,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="env:JIRA_TOKEN",
    )
    transport = SequenceTransport(
        {
            (
                "POST",
                "https://jira.example.com/rest/api/3/search/jql",
                (),
            ): [
                json_response(
                    {
                        "total": 2,
                        "isLast": False,
                        "nextPageToken": "next-page-token",
                        "issues": [
                            {
                                "id": "10001",
                                "key": "PLAT-1",
                                "fields": {
                                    "summary": "First page issue",
                                    "project": {"key": "PLAT"},
                                    "updated": "2026-03-19T10:00:00Z",
                                },
                            }
                        ],
                    }
                ),
                json_response(
                    {
                        "total": 2,
                        "isLast": True,
                        "issues": [
                            {
                                "id": "10002",
                                "key": "PLAT-2",
                                "fields": {
                                    "summary": "Second page issue",
                                    "project": {"key": "PLAT"},
                                    "updated": "2026-03-19T11:00:00Z",
                                },
                            }
                        ],
                    }
                ),
            ],
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/PLAT/permissionscheme",
                (),
            ): [
                json_response({"id": 10000}),
                json_response({"id": 10000}),
            ],
            (
                "GET",
                "https://jira.example.com/rest/api/3/permissionscheme/10000/permission",
                (),
            ): [
                json_response(
                    {
                        "permissions": [
                            {
                                "permission": "BROWSE_PROJECTS",
                                "holder": {
                                    "type": "group",
                                    "parameter": "jira-software-users",
                                    "value": "group-123",
                                },
                            }
                        ]
                    }
                ),
                json_response(
                    {
                        "permissions": [
                            {
                                "permission": "BROWSE_PROJECTS",
                                "holder": {
                                    "type": "group",
                                    "parameter": "jira-software-users",
                                    "value": "group-123",
                                },
                            }
                        ]
                    }
                ),
            ],
            (
                "GET",
                "https://jira.example.com/rest/api/3/group/member",
                (
                    ("groupId", "group-123"),
                    ("includeInactiveUsers", False),
                    ("maxResults", 50),
                    ("startAt", 0),
                ),
            ): [
                json_response(
                    {
                        "isLast": True,
                        "maxResults": 50,
                        "startAt": 0,
                        "values": [
                            {
                                "accountId": "acct-1",
                                "emailAddress": "mia@example.com",
                            }
                        ],
                    }
                ),
                json_response(
                    {
                        "isLast": True,
                        "maxResults": 50,
                        "startAt": 0,
                        "values": [
                            {
                                "accountId": "acct-1",
                                "emailAddress": "mia@example.com",
                            }
                        ],
                    }
                ),
            ],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
    )

    result = fetcher.fetch(connector, cursor_token=None)

    assert result.is_complete_snapshot is True
    assert result.next_cursor == "2026-03-19T11:00:00Z"
    assert result.next_cursor_state is not None
    assert result.next_cursor_state["kind"] == "jira.issue_search_cursor"
    assert result.next_cursor_state["updated_after"] == "2026-03-19T11:00:00Z"
    assert result.next_cursor_state["last_issue_id"] == "10002"
    assert result.next_cursor_state["last_issue_key"] == "PLAT-2"
    assert result.next_cursor_state["project_keys"] == ["PLAT"]
    assert result.next_cursor_state["deletion_reconcile_interval_hours"] == 24
    assert result.next_cursor_state["last_reconciled_at"] is not None
    assert result.stats["fetched_count"] == 2
    assert result.stats["page_count"] == 2
    assert result.stats["total_available"] == 2
    assert result.stats["deletion_reconciled"] is True
    assert [payload["key"] for payload in result.payloads] == ["PLAT-1", "PLAT-2"]


def test_google_drive_fetcher_paginates_full_snapshot_runs() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "default_allowed_principal_ids": ["group:platform"],
            "page_size": 1,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = RecordingTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 1),
                    ("pageToken", None),
                    ("q", "trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-123",
                            "name": "First doc",
                            "mimeType": "application/vnd.google-apps.document",
                            "modifiedTime": "2026-03-19T14:30:00Z",
                            "webViewLink": "https://drive.google.com/file-123",
                            "driveId": "drive-001",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Alex Example"}],
                        }
                    ],
                    "nextPageToken": "next-page",
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 1),
                    ("pageToken", "next-page"),
                    ("q", "trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(
                {
                    "files": [
                        {
                            "id": "file-456",
                            "name": "Second doc",
                            "mimeType": "application/vnd.google-apps.document",
                            "modifiedTime": "2026-03-19T15:30:00Z",
                            "webViewLink": "https://drive.google.com/file-456",
                            "driveId": "drive-001",
                            "parents": ["folder-123"],
                            "owners": [{"displayName": "Sam Example"}],
                        }
                    ]
                }
            ),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): json_response(drive_name("Platform Shared Drive")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (
                    ("driveId", "drive-001"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response({"startPageToken": "drive-token-17"}),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_folder(folder_id="folder-123", name="Roadmaps")),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): HttpResponse(status_code=200, body=b"First page", content_type="text/plain"),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_permissions()),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-456/export",
                (("mimeType", "text/plain"),),
            ): HttpResponse(status_code=200, body=b"Second page", content_type="text/plain"),
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-456/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): json_response(drive_permissions()),
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(connector, cursor_token=None)

    assert result.is_complete_snapshot is True
    assert result.next_cursor == "2026-03-19T15:30:00Z"
    assert result.next_cursor_state == {
        "kind": "google_drive.change_token",
        "start_page_token": "drive-token-17",
        "drive_id": "drive-001",
        "folder_ids": [],
    }
    assert result.stats["fetched_count"] == 2
    assert result.stats["page_count"] == 2
    assert result.stats["cursor_strategy"] == "change_token_seed"
    assert [payload["id"] for payload in result.payloads] == ["file-123", "file-456"]
    assert all(payload["path"] == ["Platform Shared Drive", "Roadmaps"] for payload in result.payloads)


def test_jira_fetcher_retries_timeout_failures_with_connector_policy() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={
            "base_url": "https://jira.example.com",
            "project_keys": ["PLAT"],
            "default_allowed_principal_ids": ["group:platform"],
            "request_timeout_seconds": 12.5,
            "max_retries": 2,
            "backoff_seconds": 0.25,
            "max_backoff_seconds": 5.0,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="env:JIRA_TOKEN",
    )
    transport = SequenceTransport(
        {
            (
                "POST",
                "https://jira.example.com/rest/api/3/search/jql",
                (),
            ): [
                SocketTimeout("timed out"),
                json_response(
                    {
                        "total": 1,
                        "isLast": True,
                        "issues": [
                            {
                                "id": "10007",
                                "key": "PLAT-7",
                                "fields": {
                                    "summary": "Retry after timeout",
                                    "project": {"key": "PLAT"},
                                    "updated": "2026-03-19T17:00:00Z",
                                },
                            }
                        ],
                    }
                ),
            ],
            (
                "GET",
                "https://jira.example.com/rest/api/3/project/PLAT/permissionscheme",
                (),
            ): [json_response({"id": 10000})],
            (
                "GET",
                "https://jira.example.com/rest/api/3/permissionscheme/10000/permission",
                (),
            ): [
                json_response(
                    {
                        "permissions": [
                            {
                                "permission": "BROWSE_PROJECTS",
                                "holder": {
                                    "type": "group",
                                    "parameter": "jira-software-users",
                                    "value": "group-123",
                                },
                            }
                        ]
                    }
                )
            ],
            (
                "GET",
                "https://jira.example.com/rest/api/3/group/member",
                (
                    ("groupId", "group-123"),
                    ("includeInactiveUsers", False),
                    ("maxResults", 50),
                    ("startAt", 0),
                ),
            ): [
                json_response(
                    {
                        "isLast": True,
                        "maxResults": 50,
                        "startAt": 0,
                        "values": [
                            {
                                "accountId": "acct-1",
                                "emailAddress": "mia@example.com",
                            }
                        ],
                    }
                )
            ],
        }
    )
    sleep_calls: list[float] = []
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver({"env:JIRA_TOKEN": "jira-token"}),
        transport=transport,
        sleep_fn=lambda seconds: sleep_calls.append(seconds),
    )

    result = fetcher.fetch(connector, cursor_token=None)

    assert result.payloads[0]["key"] == "PLAT-7"
    assert result.stats["request_retry_count"] == 1
    assert result.stats["rate_limit_retry_count"] == 0
    assert result.stats["request_backoff_seconds"] == 0.25
    assert sleep_calls == [0.25]
    assert transport.calls[0]["timeout_seconds"] == 12.5
    search_calls = [call for call in transport.calls if call["url"] == "https://jira.example.com/rest/api/3/search/jql"]
    assert len(search_calls) == 2


def test_google_drive_fetcher_honors_retry_after_for_rate_limits() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "default_allowed_principal_ids": ["group:platform"],
            "max_retries": 2,
            "backoff_seconds": 0.5,
            "max_backoff_seconds": 10.0,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                HttpResponse(
                    status_code=429,
                    body=b'{"error":"rate limited"}',
                    content_type="application/json",
                    headers={"Retry-After": "2"},
                ),
                json_response(
                    {
                        "files": [
                            {
                                "id": "file-123",
                                "name": "Connector rollout plan",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-03-19T14:30:00Z",
                                "webViewLink": "https://drive.google.com/file-123",
                                "driveId": "drive-001",
                                "parents": ["folder-123"],
                                "owners": [{"displayName": "Alex Example"}],
                            }
                        ]
                    }
                ),
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (
                    ("driveId", "drive-001"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response({"startPageToken": "drive-token-rate-limit"})],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"Ship the ingestion milestone.", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions())],
        }
    )
    sleep_calls: list[float] = []
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
        sleep_fn=lambda seconds: sleep_calls.append(seconds),
    )

    result = fetcher.fetch(connector, cursor_token=None)

    assert result.payloads[0]["id"] == "file-123"
    assert result.stats["request_retry_count"] == 1
    assert result.stats["rate_limit_retry_count"] == 1
    assert result.stats["request_backoff_seconds"] == 2.0
    assert sleep_calls == [2.0]


def test_google_drive_fetcher_caches_resolved_folder_hierarchy() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "default_allowed_principal_ids": ["group:platform"],
            "page_size": 2,
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 2),
                    ("pageToken", None),
                    ("q", "trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "files": [
                            {
                                "id": "file-123",
                                "name": "First doc",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-03-19T14:30:00Z",
                                "webViewLink": "https://drive.google.com/file-123",
                                "driveId": "drive-001",
                                "parents": ["folder-123"],
                                "owners": [{"displayName": "Alex Example"}],
                            },
                            {
                                "id": "file-456",
                                "name": "Second doc",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-03-19T15:30:00Z",
                                "webViewLink": "https://drive.google.com/file-456",
                                "driveId": "drive-001",
                                "parents": ["folder-123"],
                                "owners": [{"displayName": "Sam Example"}],
                            },
                        ]
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (
                    ("driveId", "drive-001"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response({"startPageToken": "drive-token-cache"})],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"First page", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions())],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-456/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"Second page", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-456/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions())],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(connector, cursor_token=None)

    assert [payload["path"] for payload in result.payloads] == [
        ["Platform Shared Drive", "Roadmaps"],
        ["Platform Shared Drive", "Roadmaps"],
    ]
    folder_calls = [
        call for call in transport.calls if call["url"] == "https://www.googleapis.com/drive/v3/files/folder-123"
    ]
    drive_calls = [
        call for call in transport.calls if call["url"] == "https://www.googleapis.com/drive/v3/drives/drive-001"
    ]
    assert len(folder_calls) == 1
    assert len(drive_calls) == 1


def test_google_drive_fetcher_uses_change_tokens_for_incremental_sync_and_removals() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes",
                (
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress))),nextPageToken,newStartPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("includeRemoved", "true"),
                    ("pageSize", 50),
                    ("pageToken", "change-token-1"),
                    ("restrictToMyDrive", "false"),
                    ("spaces", "drive"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "changes": [
                            {
                                "fileId": "file-123",
                                "removed": False,
                                "file": {
                                    "id": "file-123",
                                    "name": "Connector rollout plan",
                                    "mimeType": "application/vnd.google-apps.document",
                                    "modifiedTime": "2026-03-19T14:30:00Z",
                                    "webViewLink": "https://drive.google.com/file-123",
                                    "driveId": "drive-001",
                                    "parents": ["folder-123"],
                                    "owners": [{"displayName": "Alex Example"}],
                                },
                            },
                            {
                                "fileId": "file-999",
                                "removed": True,
                            },
                            {
                                "fileId": "file-321",
                                "removed": False,
                                "file": {
                                    "id": "file-321",
                                    "name": "Moved out of scope",
                                    "mimeType": "application/vnd.google-apps.document",
                                    "modifiedTime": "2026-03-19T15:00:00Z",
                                    "webViewLink": "https://drive.google.com/file-321",
                                    "driveId": "drive-001",
                                    "parents": ["folder-outside"],
                                    "owners": [{"displayName": "Sam Example"}],
                                },
                            },
                        ],
                        "newStartPageToken": "change-token-2",
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-outside",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_folder(folder_id="folder-outside", name="Finance"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"Ship the ingestion milestone.", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions())],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.change_token",
            "start_page_token": "change-token-1",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.is_complete_snapshot is False
    assert result.next_cursor == "2026-03-19T14:30:00Z"
    assert result.next_cursor_state == {
        "kind": "google_drive.change_token",
        "start_page_token": "change-token-2",
        "drive_id": "drive-001",
        "folder_ids": ["folder-123"],
    }
    assert [payload["id"] for payload in result.payloads] == ["file-123"]
    assert result.removed_external_ids == ("file-321", "file-999")
    assert result.stats["removed_change_count"] == 2
    assert result.stats["out_of_scope_count"] == 1
    assert result.stats["cursor_strategy"] == "change_token"


def test_google_drive_fetcher_does_not_delete_ambiguous_reparent_changes() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes",
                (
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress))),nextPageToken,newStartPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("includeRemoved", "true"),
                    ("pageSize", 50),
                    ("pageToken", "change-token-1"),
                    ("restrictToMyDrive", "false"),
                    ("spaces", "drive"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "changes": [
                            {
                                "fileId": "file-555",
                                "removed": False,
                                "file": {
                                    "id": "file-555",
                                    "name": "Reparenting doc",
                                    "mimeType": "application/vnd.google-apps.document",
                                    "modifiedTime": "2026-03-19T15:05:00Z",
                                    "webViewLink": "https://drive.google.com/file-555",
                                    "driveId": "drive-001",
                                    "parents": ["folder-missing"],
                                    "owners": [{"displayName": "Sam Example"}],
                                },
                            }
                        ],
                        "newStartPageToken": "change-token-2",
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-missing",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                HttpResponse(
                    status_code=404,
                    body=b'{"error":{"message":"File not found"}}',
                    content_type="application/json",
                )
            ],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.change_token",
            "start_page_token": "change-token-1",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.payloads == ()
    assert result.removed_external_ids == ()
    assert result.stats["out_of_scope_count"] == 0
    assert result.stats["ambiguous_scope_count"] == 1


def test_google_drive_fetcher_does_not_delete_changes_without_parent_metadata() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes",
                (
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress))),nextPageToken,newStartPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("includeRemoved", "true"),
                    ("pageSize", 50),
                    ("pageToken", "change-token-1"),
                    ("restrictToMyDrive", "false"),
                    ("spaces", "drive"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "changes": [
                            {
                                "fileId": "file-556",
                                "removed": False,
                                "file": {
                                    "id": "file-556",
                                    "name": "Parent metadata missing",
                                    "mimeType": "application/vnd.google-apps.document",
                                    "modifiedTime": "2026-03-19T15:06:00Z",
                                    "webViewLink": "https://drive.google.com/file-556",
                                    "driveId": "drive-001",
                                    "owners": [{"displayName": "Sam Example"}],
                                },
                            }
                        ],
                        "newStartPageToken": "change-token-2",
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.change_token",
            "start_page_token": "change-token-1",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.payloads == ()
    assert result.removed_external_ids == ()
    assert result.stats["out_of_scope_count"] == 0
    assert result.stats["ambiguous_scope_count"] == 1


def test_google_drive_fetcher_skips_documents_with_unknown_acl_state() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes",
                (
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress))),nextPageToken,newStartPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("includeRemoved", "true"),
                    ("pageSize", 50),
                    ("pageToken", "change-token-1"),
                    ("restrictToMyDrive", "false"),
                    ("spaces", "drive"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "changes": [
                            {
                                "fileId": "file-888",
                                "removed": False,
                                "file": {
                                    "id": "file-888",
                                    "name": "ACL uncertain doc",
                                    "mimeType": "application/vnd.google-apps.document",
                                    "modifiedTime": "2026-03-19T15:20:00Z",
                                    "webViewLink": "https://drive.google.com/file-888",
                                    "driveId": "drive-001",
                                    "parents": ["folder-123"],
                                    "owners": [{"displayName": "Alex Example"}],
                                },
                            }
                        ],
                        "newStartPageToken": "change-token-2",
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-888/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"Should not be indexed.", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-888/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                HttpResponse(
                    status_code=403,
                    body=b'{"error":{"message":"insufficient permissions"}}',
                    content_type="application/json",
                )
            ],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.change_token",
            "start_page_token": "change-token-1",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.payloads == ()
    assert result.removed_external_ids == ("file-888",)
    assert result.stats["ambiguous_acl_count"] == 1
    assert result.stats["acl_hidden_count"] == 1
    assert result.stats["fail_closed_removed_document_count"] == 1
    assert result.stats["ambiguous_scope_count"] == 0
    assert result.stats["out_of_scope_count"] == 0


def test_google_drive_fetcher_removes_ignored_media_files_from_incremental_changes() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes",
                (
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress))),nextPageToken,newStartPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("includeRemoved", "true"),
                    ("pageSize", 50),
                    ("pageToken", "change-token-1"),
                    ("restrictToMyDrive", "false"),
                    ("spaces", "drive"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "changes": [
                            {
                                "fileId": "file-video-888",
                                "removed": False,
                                "file": {
                                    "id": "file-video-888",
                                    "name": "Launch recording",
                                    "mimeType": "video/mp4",
                                    "modifiedTime": "2026-03-19T15:20:00Z",
                                    "webViewLink": "https://drive.google.com/file-video-888",
                                    "driveId": "drive-001",
                                    "parents": ["folder-123"],
                                    "owners": [{"displayName": "Alex Example"}],
                                    "permissions": [
                                        {"type": "group", "emailAddress": "platform@example.com"},
                                    ],
                                },
                            }
                        ],
                        "newStartPageToken": "change-token-2",
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.change_token",
            "start_page_token": "change-token-1",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.payloads == ()
    assert result.removed_external_ids == ("file-video-888",)
    assert result.stats["fetched_count"] == 0
    assert result.stats["ignored_mime_count"] == 1
    assert result.stats["removed_change_count"] == 1
    assert all("/export" not in str(call["url"]) for call in transport.calls)
    assert all("/permissions" not in str(call["url"]) for call in transport.calls)


def test_google_drive_fetcher_fail_closes_changes_without_file_metadata() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes",
                (
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress))),nextPageToken,newStartPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("includeRemoved", "true"),
                    ("pageSize", 50),
                    ("pageToken", "change-token-1"),
                    ("restrictToMyDrive", "false"),
                    ("spaces", "drive"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "changes": [
                            {
                                "fileId": "file-404",
                                "removed": False,
                            }
                        ],
                        "newStartPageToken": "change-token-2",
                    }
                )
            ],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.change_token",
            "start_page_token": "change-token-1",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.payloads == ()
    assert result.removed_external_ids == ("file-404",)
    assert result.stats["missing_file_count"] == 1
    assert result.stats["fail_closed_removed_document_count"] == 1
    assert result.stats["removed_change_count"] == 1


def test_google_drive_fetcher_treats_any_parent_chain_in_scope_as_retained() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes",
                (
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress))),nextPageToken,newStartPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("includeRemoved", "true"),
                    ("pageSize", 50),
                    ("pageToken", "change-token-1"),
                    ("restrictToMyDrive", "false"),
                    ("spaces", "drive"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "changes": [
                            {
                                "fileId": "file-777",
                                "removed": False,
                                "file": {
                                    "id": "file-777",
                                    "name": "Multi-parent doc",
                                    "mimeType": "application/vnd.google-apps.document",
                                    "modifiedTime": "2026-03-19T15:10:00Z",
                                    "webViewLink": "https://drive.google.com/file-777",
                                    "driveId": "drive-001",
                                    "parents": ["folder-outside", "folder-123"],
                                    "owners": [{"displayName": "Alex Example"}],
                                },
                            }
                        ],
                        "newStartPageToken": "change-token-2",
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-outside",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_folder(folder_id="folder-outside", name="Finance"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-777/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"Retained after reparent.", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-777/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions())],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.change_token",
            "start_page_token": "change-token-1",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert [payload["id"] for payload in result.payloads] == ["file-777"]
    assert result.removed_external_ids == ()
    assert result.stats["out_of_scope_count"] == 0
    assert result.stats["ambiguous_scope_count"] == 0
    assert result.payloads[0]["parent_ids"] == ["folder-outside", "folder-123"]


def test_google_drive_fetcher_recovers_from_invalid_change_token_with_full_listing() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes",
                (
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "changes(fileId,removed,file(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress))),nextPageToken,newStartPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("includeRemoved", "true"),
                    ("pageSize", 50),
                    ("pageToken", "stale-change-token"),
                    ("restrictToMyDrive", "false"),
                    ("spaces", "drive"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                HttpResponse(
                    status_code=410,
                    body=b'{"error":{"message":"Change token is no longer valid."}}',
                    content_type="application/json",
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "files": [
                            {
                                "id": "file-123",
                                "name": "Recovered rollout plan",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-03-19T16:30:00Z",
                                "webViewLink": "https://drive.google.com/file-123",
                                "driveId": "drive-001",
                                "parents": ["folder-123"],
                                "owners": [{"displayName": "Alex Example"}],
                            }
                        ]
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (
                    ("driveId", "drive-001"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response({"startPageToken": "recovered-change-token"})],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-123",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(drive_folder(folder_id="folder-123", name="Roadmaps"))
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"Recovered content.", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-123/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions())],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.change_token",
            "start_page_token": "stale-change-token",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    assert result.is_complete_snapshot is True
    assert result.next_cursor == "2026-03-19T16:30:00Z"
    assert result.next_cursor_state == {
        "kind": "google_drive.change_token",
        "start_page_token": "recovered-change-token",
        "drive_id": "drive-001",
        "folder_ids": ["folder-123"],
    }
    assert [payload["id"] for payload in result.payloads] == ["file-123"]
    assert result.stats["cursor_strategy"] == "change_token_recovery"
    assert result.stats["recovery_reason"] == "invalid_change_token"
    assert result.stats["fetched_count"] == 1


def test_google_drive_fetcher_resets_change_token_when_folder_scope_changes() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={
            "drive_id": "drive-001",
            "folder_ids": ["folder-456"],
            "default_allowed_principal_ids": ["group:platform"],
        },
        credential_auth_kind="oauth",
        credential_secret_ref="projects/test/secrets/google-drive-oauth",
    )
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (
                    ("corpora", "drive"),
                    ("driveId", "drive-001"),
                    (
                        "fields",
                        "files(id,name,mimeType,modifiedTime,webViewLink,driveId,parents,owners(displayName,emailAddress)),nextPageToken",
                    ),
                    ("includeItemsFromAllDrives", "true"),
                    ("orderBy", "modifiedTime"),
                    ("pageSize", 50),
                    ("pageToken", None),
                    ("q", "trashed = false"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(
                    {
                        "files": [
                            {
                                "id": "file-456",
                                "name": "Scope-recovered document",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": "2026-03-19T16:45:00Z",
                                "webViewLink": "https://drive.google.com/file-456",
                                "driveId": "drive-001",
                                "parents": ["folder-456"],
                                "owners": [{"displayName": "Alex Example"}],
                            }
                        ]
                    }
                )
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [json_response(drive_name("Platform Shared Drive"))],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/changes/startPageToken",
                (
                    ("driveId", "drive-001"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response({"startPageToken": "scope-reset-token"})],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/folder-456",
                (
                    ("fields", "id,name,parents,mimeType"),
                    ("supportsAllDrives", "true"),
                ),
            ): [
                json_response(drive_folder(folder_id="folder-456", name="Updated Scope"))
            ],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-456/export",
                (("mimeType", "text/plain"),),
            ): [HttpResponse(status_code=200, body=b"Recovered after scope change.", content_type="text/plain")],
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files/file-456/permissions",
                (
                    ("fields", "permissions(type,emailAddress,domain,role,deleted,permissionDetails(inherited,inheritedFrom,permissionType,role))"),
                    ("supportsAllDrives", "true"),
                ),
            ): [json_response(drive_permissions())],
        }
    )
    fetcher = DefaultConnectorFetcher(
        secret_resolver=StaticSecretResolver(
            {"projects/test/secrets/google-drive-oauth": "drive-token"}
        ),
        transport=transport,
    )

    result = fetcher.fetch(
        connector,
        cursor_token=None,
        cursor_state={
            "kind": "google_drive.change_token",
            "start_page_token": "old-scope-token",
            "drive_id": "drive-001",
            "folder_ids": ["folder-123"],
        },
    )

    changes_calls = [
        call for call in transport.calls if call["url"] == "https://www.googleapis.com/drive/v3/changes"
    ]
    assert changes_calls == []
    assert result.is_complete_snapshot is True
    assert result.next_cursor == "2026-03-19T16:45:00Z"
    assert result.next_cursor_state == {
        "kind": "google_drive.change_token",
        "start_page_token": "scope-reset-token",
        "drive_id": "drive-001",
        "folder_ids": ["folder-456"],
    }
    assert [payload["id"] for payload in result.payloads] == ["file-456"]
    assert result.stats["cursor_strategy"] == "change_token_recovery"
    assert result.stats["recovery_reason"] == "scope_changed"


def test_connector_request_context_refreshes_jira_oauth_access_tokens(monkeypatch) -> None:
    context = ConnectorRequestContext()
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={},
        credential_auth_kind="oauth_refresh_token",
        credential_value="refresh-token-123",
    )
    refresh_token_bundle = SimpleNamespace(access_token="access-token-123")

    monkeypatch.setattr("data_genie_plugin_jira.worker.plugin.refresh_jira_access_token", lambda **_: refresh_token_bundle)

    assert context.resolve_access_token(connector) == "access-token-123"


def test_connector_request_context_persists_rotated_jira_refresh_tokens(monkeypatch) -> None:
    persisted: list[tuple[uuid.UUID, str]] = []
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={},
        credential_auth_kind="oauth_refresh_token",
        credential_value="refresh-token-123",
    )
    context = ConnectorRequestContext(
        persist_connector_credential=lambda current_connector, secret_ref: persisted.append(
            (current_connector.id, secret_ref)
        )
    )
    refresh_token_bundle = SimpleNamespace(
        access_token="access-token-123",
        refresh_token="refresh-token-456",
    )

    monkeypatch.setattr("data_genie_plugin_jira.worker.plugin.refresh_jira_access_token", lambda **_: refresh_token_bundle)

    assert context.resolve_access_token(connector) == "access-token-123"
    assert persisted == [(connector.id, "refresh-token-456")]


def test_connector_request_context_refreshes_google_drive_oauth_access_tokens(monkeypatch) -> None:
    context = ConnectorRequestContext()
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={"drive_id": "drive-001"},
        credential_auth_kind="oauth_refresh_token",
        credential_value="refresh-token-123",
    )
    refresh_token_bundle = SimpleNamespace(access_token="access-token-123", refresh_token="refresh-token-123")

    monkeypatch.setattr("data_genie_plugin_google_drive.worker.plugin.refresh_google_drive_access_token", lambda **_: refresh_token_bundle)

    assert context.resolve_access_token(connector) == "access-token-123"


def test_connector_request_context_persists_rotated_google_drive_refresh_tokens(monkeypatch) -> None:
    persisted: list[tuple[uuid.UUID, str]] = []
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="google_drive",
        name="Shared Drive Docs",
        status="active",
        config_json={"drive_id": "drive-001"},
        credential_auth_kind="oauth_refresh_token",
        credential_value="refresh-token-123",
    )
    context = ConnectorRequestContext(
        persist_connector_credential=lambda current_connector, secret_ref: persisted.append(
            (current_connector.id, secret_ref)
        )
    )
    refresh_token_bundle = SimpleNamespace(
        access_token="access-token-123",
        refresh_token="refresh-token-456",
    )

    monkeypatch.setattr("data_genie_plugin_google_drive.worker.plugin.refresh_google_drive_access_token", lambda **_: refresh_token_bundle)

    assert context.resolve_access_token(connector) == "access-token-123"
    assert persisted == [(connector.id, "refresh-token-456")]


def test_connector_request_context_prefers_stored_connector_credentials() -> None:
    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={},
        credential_auth_kind="oauth",
        credential_secret_ref=None,
        credential_stored_value="stored-access-token",
    )
    context = ConnectorRequestContext()

    assert context.resolve_access_token(connector) == "stored-access-token"


def test_connector_request_context_builds_request_policy_from_env_backed_values(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_TEST_TIMEOUT", "12.5")
    monkeypatch.setenv("DATA_GENIE_TEST_MAX_RETRIES", "2")
    monkeypatch.setenv("DATA_GENIE_TEST_BACKOFF", "0.25")
    monkeypatch.setenv("DATA_GENIE_TEST_MAX_BACKOFF", "5")

    connector = ConnectorRecord(
        id=uuid.uuid4(),
        connector_type="jira",
        name="Platform Jira",
        status="active",
        config_json={
            "request_timeout_seconds": "env:DATA_GENIE_TEST_TIMEOUT",
            "max_retries": "env:DATA_GENIE_TEST_MAX_RETRIES",
            "backoff_seconds": "env:DATA_GENIE_TEST_BACKOFF",
            "max_backoff_seconds": "env:DATA_GENIE_TEST_MAX_BACKOFF",
        },
    )
    context = ConnectorRequestContext()

    policy = context.build_request_policy(connector)

    assert policy.timeout_seconds == 12.5
    assert policy.max_retries == 2
    assert policy.backoff_seconds == 0.25
    assert policy.max_backoff_seconds == 5.0


def test_google_drive_connector_supports_env_backed_config_fields(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_TEST_DRIVE_ID", "drive-001")
    monkeypatch.setenv("DATA_GENIE_TEST_FOLDER_IDS", "folder-123,folder-456")
    monkeypatch.setenv("DATA_GENIE_TEST_DELEGATED_EMAIL", "reader@example.com")

    connector = build_google_drive_connector(
        drive_id="env:DATA_GENIE_TEST_DRIVE_ID",
        extra_config={
            "folder_ids": "env:DATA_GENIE_TEST_FOLDER_IDS",
            "delegated_user_email": "env:DATA_GENIE_TEST_DELEGATED_EMAIL",
        },
    )
    context = ConnectorRequestContext()

    assert context.build_request_policy(connector) == context.default_request_policy
    assert require_string_config(connector, "drive_id") == "drive-001"
    assert read_string_list_config(connector.config_json["folder_ids"]) == ["folder-123", "folder-456"]
    assert resolve_string_config(connector.config_json["delegated_user_email"]) == "reader@example.com"


def test_google_drive_client_retries_once_after_unauthorized_with_refreshed_token() -> None:
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (("pageSize", 1), ("q", "trashed = false"), ("supportsAllDrives", "true")),
            ): [
                HttpResponse(
                    status_code=401,
                    body=json.dumps({"error": {"message": "invalid authentication credentials"}}).encode("utf-8"),
                    content_type="application/json",
                ),
                json_response({"files": [], "nextPageToken": None}),
            ]
        }
    )
    fetcher = build_google_drive_fetcher(transport)
    google_drive_fetcher = cast(Any, cast(Any, fetcher._fetchers_by_connector_type)["google_drive"])
    client = google_drive_fetcher._client
    persisted: list[str] = []
    access_token_manager = GoogleDriveAccessTokenManager(
        connector_id=str(uuid.uuid4()),
        connector_name="Shared Drive Docs",
        credential_auth_kind="oauth_refresh_token",
        current_access_token="access-token-1",
        current_refresh_token="refresh-token-1",
        persist_refresh_token=persisted.append,
        refresh_access_token_fn=lambda _current_refresh_token: next(refresh_calls),
    )

    refresh_calls = iter(
        [
            GoogleDriveOAuthTokenBundle(
                access_token="access-token-2",
                refresh_token="refresh-token-2",
                access_token_expires_at=datetime.now(tz=UTC),
            ),
        ]
    )

    outcome = client._request_with_access_token_manager(
        access_token_manager=access_token_manager,
        method="GET",
        url="https://www.googleapis.com/drive/v3/files",
        headers={},
        query={"q": "trashed = false", "pageSize": 1, "supportsAllDrives": "true"},
        request_policy=google_drive_fetcher.runtime.default_request_policy,
    )

    assert outcome.response.status_code == 200
    assert persisted == ["refresh-token-2"]
    assert transport.calls[0]["headers"]["Authorization"] == "Bearer access-token-1"
    assert transport.calls[1]["headers"]["Authorization"] == "Bearer access-token-2"


def test_google_drive_client_retries_once_after_unauthorized_with_service_account_token() -> None:
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/files",
                (("pageSize", 1), ("q", "trashed = false"), ("supportsAllDrives", "true")),
            ): [
                HttpResponse(
                    status_code=401,
                    body=json.dumps({"error": {"message": "invalid authentication credentials"}}).encode("utf-8"),
                    content_type="application/json",
                ),
                json_response({"files": [], "nextPageToken": None}),
            ]
        }
    )
    fetcher = build_google_drive_fetcher(transport)
    google_drive_fetcher = cast(Any, cast(Any, fetcher._fetchers_by_connector_type)["google_drive"])
    client = google_drive_fetcher._client
    refreshed_tokens = iter(["service-account-token-2"])
    access_token_manager = GoogleDriveAccessTokenManager(
        connector_id=str(uuid.uuid4()),
        connector_name="Shared Drive Docs",
        credential_auth_kind="service_account",
        current_access_token="service-account-token-1",
        refresh_access_token_fn=lambda _current_refresh_token: next(refreshed_tokens),
    )

    outcome = client._request_with_access_token_manager(
        access_token_manager=access_token_manager,
        method="GET",
        url="https://www.googleapis.com/drive/v3/files",
        headers={},
        query={"q": "trashed = false", "pageSize": 1, "supportsAllDrives": "true"},
        request_policy=google_drive_fetcher.runtime.default_request_policy,
    )

    assert outcome.response.status_code == 200
    assert transport.calls[0]["headers"]["Authorization"] == "Bearer service-account-token-1"
    assert transport.calls[1]["headers"]["Authorization"] == "Bearer service-account-token-2"


def test_google_drive_path_resolver_retries_drive_name_lookup_with_service_account_token() -> None:
    transport = SequenceTransport(
        {
            (
                "GET",
                "https://www.googleapis.com/drive/v3/drives/drive-001",
                (("fields", "name"),),
            ): [
                HttpResponse(
                    status_code=401,
                    body=json.dumps({"error": {"message": "invalid authentication credentials"}}).encode("utf-8"),
                    content_type="application/json",
                ),
                json_response(drive_name("Platform Shared Drive")),
            ]
        }
    )
    fetcher = build_google_drive_fetcher(transport)
    google_drive_fetcher = cast(Any, cast(Any, fetcher._fetchers_by_connector_type)["google_drive"])
    path_resolver = google_drive_fetcher._client._path_resolver
    refreshed_tokens = iter(["service-account-token-2"])
    access_token_manager = GoogleDriveAccessTokenManager(
        connector_id=str(uuid.uuid4()),
        connector_name="Shared Drive Docs",
        credential_auth_kind="service_account",
        current_access_token="service-account-token-1",
        refresh_access_token_fn=lambda _current_refresh_token: next(refreshed_tokens),
    )

    resolved_drive_name, outcome = path_resolver.fetch_drive_name(
        drive_id="drive-001",
        access_token_manager=access_token_manager,
        request_policy=google_drive_fetcher.runtime.default_request_policy,
    )

    assert resolved_drive_name == "Platform Shared Drive"
    assert outcome is not None
    assert outcome.response.status_code == 200
    assert transport.calls[0]["headers"]["Authorization"] == "Bearer service-account-token-1"
    assert transport.calls[1]["headers"]["Authorization"] == "Bearer service-account-token-2"


def test_google_drive_access_token_manager_refreshes_oauth_token_60_seconds_before_expiry() -> None:
    persisted: list[str] = []
    refresh_calls = iter(
        [
            GoogleDriveOAuthTokenBundle(
                access_token="access-token-2",
                refresh_token="refresh-token-2",
                access_token_expires_at=datetime(2026, 3, 28, 12, 30, tzinfo=UTC),
            )
        ]
    )
    manager = GoogleDriveAccessTokenManager(
        connector_id=str(uuid.uuid4()),
        connector_name="Shared Drive Docs",
        credential_auth_kind="oauth_refresh_token",
        current_access_token="access-token-1",
        current_access_token_expires_at=datetime(2026, 3, 28, 12, 0, 30, tzinfo=UTC),
        current_refresh_token="refresh-token-1",
        persist_refresh_token=persisted.append,
        refresh_access_token_fn=lambda _current_refresh_token: next(refresh_calls),
        now_fn=lambda: datetime(2026, 3, 28, 11, 59, 30, tzinfo=UTC),
    )

    assert manager.get_access_token() == "access-token-2"
    assert persisted == ["refresh-token-2"]


def test_google_drive_access_token_manager_refreshes_service_account_token_60_seconds_before_expiry() -> None:
    refreshed_tokens = iter(
        [
            GoogleDriveOAuthTokenBundle(
                access_token="service-account-token-2",
                refresh_token="",
                access_token_expires_at=datetime(2026, 3, 28, 12, 30, tzinfo=UTC),
            )
        ]
    )
    manager = GoogleDriveAccessTokenManager(
        connector_id=str(uuid.uuid4()),
        connector_name="Shared Drive Docs",
        credential_auth_kind="service_account",
        current_access_token="service-account-token-1",
        current_access_token_expires_at=datetime(2026, 3, 28, 12, 0, 30, tzinfo=UTC),
        refresh_access_token_fn=lambda _current_refresh_token: next(refreshed_tokens),
        now_fn=lambda: datetime(2026, 3, 28, 11, 59, 30, tzinfo=UTC),
    )

    assert manager.get_access_token() == "service-account-token-2"


def json_response(payload: dict[str, object]) -> HttpResponse:
    return HttpResponse(
        status_code=200,
        body=json.dumps(payload).encode("utf-8"),
        content_type="application/json",
    )

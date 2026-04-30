from __future__ import annotations

import logging

logger = logging.getLogger("data_genie.worker.fetchers")

MAX_LOG_SAMPLE_IDS = 5
DEFAULT_GOOGLE_DRIVE_MAX_PARALLEL_FILE_REQUESTS = 10
DEFAULT_GOOGLE_DRIVE_IGNORED_MIME_TYPE_PREFIXES = (
    "image/",
    "audio/",
    "video/",
)
DEFAULT_GOOGLE_DRIVE_MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024
GOOGLE_DRIVE_FILE_SIZE_FIELDS = "size,quotaBytesUsed"
GOOGLE_DRIVE_PERMISSION_FIELDS = (
    "permissions(type,emailAddress,domain,role,deleted,"
    "permissionDetails(inherited,inheritedFrom,permissionType,role))"
)
GOOGLE_DRIVE_BASE_FILE_FIELDS = (
    "id,name,mimeType,modifiedTime,webViewLink,driveId,parents,"
    "owners(displayName,emailAddress),size,quotaBytesUsed"
)
GOOGLE_DRIVE_FILE_FIELDS = (
    f"{GOOGLE_DRIVE_BASE_FILE_FIELDS},{GOOGLE_DRIVE_PERMISSION_FIELDS}"
)
GOOGLE_DRIVE_LEGACY_FILES_FIELDS = f"files({GOOGLE_DRIVE_BASE_FILE_FIELDS}),nextPageToken"
GOOGLE_DRIVE_CHANGE_FILE_FIELDS = f"file({GOOGLE_DRIVE_FILE_FIELDS})"
GOOGLE_DRIVE_LEGACY_CHANGE_FILE_FIELDS = f"file({GOOGLE_DRIVE_BASE_FILE_FIELDS})"
GOOGLE_DRIVE_QUERY_MODE_INLINE = "inline_permissions"
GOOGLE_DRIVE_QUERY_MODE_NO_INLINE = "without_inline_permissions"
GOOGLE_DRIVE_QUERY_MODE_SIMPLIFIED = "simplified_query"

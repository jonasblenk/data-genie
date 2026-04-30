from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
import json
import logging
from socket import timeout as SocketTimeout
from time import monotonic, sleep
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.config import get_settings
from app.repository import ConnectorRecord
from app.secrets import EnvironmentSecretResolver, SecretResolver
from data_genie_plugin_base import ConnectorType
from data_genie_shared.config_refs import ConfigReferenceError, resolve_float_value, resolve_string_list_value, resolve_string_value

logger = logging.getLogger("data_genie.worker.fetchers")


@dataclass(frozen=True, slots=True)
class FetchResult:
    connector_type: ConnectorType
    payloads: tuple[dict[str, Any], ...]
    raw_documents: dict[str, dict[str, Any]]
    next_cursor: str | None
    next_cursor_state: dict[str, object] | None
    is_complete_snapshot: bool
    stats: dict[str, object]
    removed_external_ids: tuple[str, ...] = ()


type FetchBatchHandler = Callable[[tuple[dict[str, Any], ...], dict[str, dict[str, Any]]], None]
type FetchProgressHandler = Callable[[dict[str, Any]], None]


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status_code: int
    body: bytes
    content_type: str | None
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RequestPolicy:
    timeout_seconds: float
    max_retries: int
    backoff_seconds: float
    max_backoff_seconds: float


@dataclass(frozen=True, slots=True)
class RequestOutcome:
    response: HttpResponse
    retry_count: int
    rate_limit_retry_count: int
    backoff_seconds: float


@dataclass(slots=True)
class RequestMetrics:
    retry_count: int = 0
    rate_limit_retry_count: int = 0
    backoff_seconds: float = 0.0

    def add(self, outcome: RequestOutcome | None) -> None:
        if outcome is None:
            return
        self.retry_count += outcome.retry_count
        self.rate_limit_retry_count += outcome.rate_limit_retry_count
        self.backoff_seconds += outcome.backoff_seconds

    def extend(self, other: "RequestMetrics") -> None:
        self.retry_count += other.retry_count
        self.rate_limit_retry_count += other.rate_limit_retry_count
        self.backoff_seconds += other.backoff_seconds


class HttpTransport(Protocol):
    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        query: dict[str, object] | None = None,
        body: bytes | None = None,
        timeout_seconds: float | None = None,
    ) -> HttpResponse:
        ...


class UrlLibHttpTransport:
    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        query: dict[str, object] | None = None,
        body: bytes | None = None,
        timeout_seconds: float | None = None,
    ) -> HttpResponse:
        if query:
            url = f"{url}?{urlencode({key: value for key, value in query.items() if value is not None}, doseq=True)}"

        request = Request(url=url, method=method, headers=headers, data=body)
        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                return HttpResponse(
                    status_code=response.status,
                    body=response.read(),
                    content_type=response.headers.get("Content-Type"),
                    headers=dict(response.headers.items()),
                )
        except HTTPError as exc:
            return HttpResponse(
                status_code=exc.code,
                body=exc.read(),
                content_type=exc.headers.get("Content-Type"),
                headers=dict(exc.headers.items()),
            )


class ConnectorFetcher(Protocol):
    def fetch(
        self,
        connector: ConnectorRecord,
        *,
        cursor_token: str | None,
        cursor_state: dict[str, object] | None = None,
        batch_handler: FetchBatchHandler | None = None,
        progress_handler: FetchProgressHandler | None = None,
    ) -> FetchResult:
        ...


class ConnectorRequestContext:
    def __init__(
        self,
        *,
        secret_resolver: SecretResolver | None = None,
        transport: HttpTransport | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        persist_connector_credential: Callable[[ConnectorRecord, str], None] | None = None,
    ) -> None:
        settings = get_settings()
        self.secret_resolver = secret_resolver or EnvironmentSecretResolver()
        self.transport = transport or UrlLibHttpTransport()
        self.default_request_policy = RequestPolicy(
            timeout_seconds=settings.source_request_timeout_seconds,
            max_retries=settings.source_request_max_retries,
            backoff_seconds=settings.source_request_backoff_seconds,
            max_backoff_seconds=settings.source_request_max_backoff_seconds,
        )
        self.sleep_fn = sleep_fn or sleep
        self.persist_connector_credential = persist_connector_credential

    def build_request_policy(self, connector: ConnectorRecord) -> RequestPolicy:
        return RequestPolicy(
            timeout_seconds=read_positive_float_config(
                connector.config_json.get("request_timeout_seconds"),
                default=self.default_request_policy.timeout_seconds,
            ),
            max_retries=read_non_negative_int_config(
                connector.config_json.get("max_retries"),
                default=self.default_request_policy.max_retries,
            ),
            backoff_seconds=read_positive_float_config(
                connector.config_json.get("backoff_seconds"),
                default=self.default_request_policy.backoff_seconds,
            ),
            max_backoff_seconds=read_positive_float_config(
                connector.config_json.get("max_backoff_seconds"),
                default=self.default_request_policy.max_backoff_seconds,
            ),
        )

    def resolve_access_token(self, connector: ConnectorRecord) -> str:
        from data_genie_plugin_base.worker_runtime import get_plugin_registry

        if connector.credential_value:
            credential_value = connector.credential_value
        elif connector.credential_env_ref:
            credential_value = self.secret_resolver.resolve(connector.credential_env_ref)
        else:
            raise ValueError(f"Connector {connector.name!r} is missing credential metadata.")
        return get_plugin_registry().get_by_connector_type(connector.connector_type).resolve_access_token(
            runtime=self,
            connector=connector,
            credential_value=credential_value,
        )

    def request_with_retries(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        query: dict[str, object] | None,
        body: bytes | None = None,
        request_policy: RequestPolicy,
    ) -> RequestOutcome:
        retry_count = 0
        rate_limit_retry_count = 0
        backoff_seconds_total = 0.0
        redacted_headers = redact_headers(headers)

        while True:
            started_at = monotonic()
            try:
                logger.debug(
                    "source_request_started method=%s url=%s retry=%s timeout_seconds=%s query=%s headers=%s",
                    method,
                    url,
                    retry_count,
                    request_policy.timeout_seconds,
                    summarize_query(query),
                    redacted_headers,
                )
                response = self.transport.request(
                    method=method,
                    url=url,
                    headers=headers,
                    query=query,
                    body=body,
                    timeout_seconds=request_policy.timeout_seconds,
                )
            except Exception as exc:
                elapsed_seconds = monotonic() - started_at
                logger.warning(
                    "source_request_transport_error method=%s url=%s retry=%s elapsed_seconds=%.3f error_type=%s error=%s",
                    method,
                    url,
                    retry_count,
                    elapsed_seconds,
                    type(exc).__name__,
                    exc,
                )
                if retry_count >= request_policy.max_retries or not is_retryable_transport_error(exc):
                    raise ValueError(
                        f"Source API request failed after {retry_count + 1} attempts: {exc}"
                    ) from exc

                wait_seconds = compute_backoff_seconds(
                    retry_index=retry_count,
                    backoff_seconds=request_policy.backoff_seconds,
                    max_backoff_seconds=request_policy.max_backoff_seconds,
                    retry_after_header=None,
                )
                retry_count += 1
                backoff_seconds_total += wait_seconds
                logger.info(
                    "source_request_retrying method=%s url=%s next_retry=%s wait_seconds=%.3f",
                    method,
                    url,
                    retry_count,
                    wait_seconds,
                )
                self.sleep_fn(wait_seconds)
                continue

            elapsed_seconds = monotonic() - started_at
            logger.debug(
                "source_request_finished method=%s url=%s status=%s retry=%s elapsed_seconds=%.3f",
                method,
                url,
                response.status_code,
                retry_count,
                elapsed_seconds,
            )
            if response.status_code not in RETRYABLE_STATUS_CODES or retry_count >= request_policy.max_retries:
                return RequestOutcome(
                    response=response,
                    retry_count=retry_count,
                    rate_limit_retry_count=rate_limit_retry_count,
                    backoff_seconds=backoff_seconds_total,
                )

            wait_seconds = compute_backoff_seconds(
                retry_index=retry_count,
                backoff_seconds=request_policy.backoff_seconds,
                max_backoff_seconds=request_policy.max_backoff_seconds,
                retry_after_header=response.headers.get("Retry-After"),
            )
            retry_count += 1
            if response.status_code == 429:
                rate_limit_retry_count += 1
            backoff_seconds_total += wait_seconds
            logger.info(
                "source_request_retrying method=%s url=%s status=%s next_retry=%s wait_seconds=%.3f",
                method,
                url,
                response.status_code,
                retry_count,
                wait_seconds,
            )
            self.sleep_fn(wait_seconds)


def decode_json_response(response: HttpResponse) -> dict[str, Any]:
    if response.status_code >= 400:
        detail = read_error_response_detail(response)
        if detail:
            raise ValueError(f"Source API request failed with status={response.status_code}: {detail}")
        raise ValueError(f"Source API request failed with status={response.status_code}.")
    payload = json.loads(response.body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Source API response must be a JSON object.")
    return payload


def read_error_response_detail(response: HttpResponse) -> str | None:
    if not response.body:
        return None
    try:
        payload = json.loads(response.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return response.body.decode("utf-8", errors="ignore").strip() or None
    if not isinstance(payload, dict):
        return None
    error = payload.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()
    if isinstance(error, str) and error.strip():
        return error.strip()
    message = payload.get("message")
    if isinstance(message, str) and message.strip():
        return message.strip()
    return None


def redact_headers(headers: dict[str, str]) -> dict[str, str]:
    redacted: dict[str, str] = {}
    for key, value in headers.items():
        redacted[key] = "Bearer ***" if key.lower() == "authorization" else value
    return redacted


def summarize_query(query: dict[str, object] | None) -> dict[str, object] | None:
    if query is None:
        return None
    summarized: dict[str, object] = {}
    for key, value in query.items():
        if key == "q" and isinstance(value, str) and len(value) > 160:
            summarized[key] = value[:157] + "..."
        else:
            summarized[key] = value
    return summarized


def require_string_config(connector: ConnectorRecord, key: str) -> str:
    value = resolve_string_config(connector.config_json.get(key))
    if value is None:
        raise ValueError(f"Connector {connector.name!r} is missing required config key {key!r}.")
    return value


def require_string_list_config(connector: ConnectorRecord, key: str) -> list[str]:
    values = read_string_list_config(connector.config_json.get(key))
    if not values:
        raise ValueError(f"Connector {connector.name!r} is missing required config key {key!r}.")
    return values


def read_string_list_config(value: object) -> list[str]:
    try:
        return resolve_string_list_value(value)
    except ConfigReferenceError:
        return []


def resolve_string_config(value: object) -> str | None:
    try:
        return resolve_string_value(value)
    except ConfigReferenceError:
        return None


def read_default_allowed_principal_ids(connector: ConnectorRecord) -> list[str]:
    return read_string_list_config(connector.config_json.get("default_allowed_principal_ids"))


def read_positive_int(value: object, *, default: int) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str):
        normalized = value.strip()
        if normalized.isdigit():
            parsed = int(normalized)
            if parsed > 0:
                return parsed
    return default


def read_non_negative_int(value: object, *, default: int) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, str):
        normalized = value.strip()
        if normalized.isdigit():
            return int(normalized)
    return default


def read_non_negative_int_config(value: object, *, default: int) -> int:
    try:
        resolved_value = resolve_float_value(value)
    except ConfigReferenceError:
        return default
    if resolved_value is None or resolved_value < 0 or not resolved_value.is_integer():
        return default
    return int(resolved_value)


def read_positive_float_config(value: object, *, default: float) -> float:
    try:
        resolved_value = resolve_float_value(value)
    except ConfigReferenceError:
        return default
    if resolved_value is None or resolved_value <= 0:
        return default
    return float(resolved_value)


def normalize_optional_string(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    return normalized or None


def read_nested_string(payload: object, path: tuple[str, ...]) -> str | None:
    current = payload
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return normalize_optional_string(current)


def max_cursor(current: str | None, candidate: str | None) -> str | None:
    if not candidate:
        return current
    if not current or candidate > current:
        return candidate
    return current


def is_retryable_transport_error(exc: Exception) -> bool:
    return isinstance(exc, (TimeoutError, SocketTimeout, URLError))


def compute_backoff_seconds(
    *,
    retry_index: int,
    backoff_seconds: float,
    max_backoff_seconds: float,
    retry_after_header: str | None,
) -> float:
    retry_after_seconds = parse_retry_after_seconds(retry_after_header)
    if retry_after_seconds is not None:
        return min(retry_after_seconds, max_backoff_seconds)
    return min(backoff_seconds * (2**retry_index), max_backoff_seconds)


def parse_retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    normalized = value.strip()
    if not normalized:
        return None
    try:
        return max(float(normalized), 0.0)
    except ValueError:
        pass
    try:
        retry_at = parsedate_to_datetime(normalized)
    except (TypeError, ValueError, IndexError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=UTC)
    return max((retry_at - datetime.now(tz=UTC)).total_seconds(), 0.0)


def parse_iso8601_datetime(value: str | None) -> datetime | None:
    normalized = normalize_optional_string(value)
    if normalized is None:
        return None
    candidate = normalized[:-1] + "+00:00" if normalized.endswith("Z") else normalized
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def utcnow() -> datetime:
    return datetime.now(tz=UTC)


RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})

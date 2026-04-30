from __future__ import annotations

import json
from threading import BrokenBarrierError, Barrier, Lock
from typing import TypedDict

from app.fetchers import HttpResponse

GOOGLE_DRIVE_PERMISSION_FIELDS = (
    "permissions(type,emailAddress,domain,role,deleted,"
    "permissionDetails(inherited,inheritedFrom,permissionType,role))"
)
GOOGLE_DRIVE_FILE_SIZE_FIELDS = "size,quotaBytesUsed"
GOOGLE_DRIVE_OAUTH_SECRET_REF = "projects/test/secrets/google-drive-oauth"
GOOGLE_DRIVE_OAUTH_SECRET_VALUE = "drive-token"


def normalize_transport_query(query: dict[str, object] | None) -> tuple[tuple[str, object], ...]:
    normalized_items: list[tuple[str, object]] = []
    for key, value in (query or {}).items():
        if key == "fields" and isinstance(value, list):
            value = ",".join(str(item) for item in value)
        if key == "fields" and isinstance(value, str):
            value = value.replace(f",{GOOGLE_DRIVE_PERMISSION_FIELDS}", "")
            value = value.replace(f",{GOOGLE_DRIVE_FILE_SIZE_FIELDS}", "")
        normalized_items.append((key, value))
    return tuple(sorted(normalized_items))


def normalize_transport_request(
    query: dict[str, object] | None,
    body: bytes | None,
) -> tuple[tuple[str, object], ...]:
    combined = dict(query or {})
    if body:
        payload = json.loads(body.decode("utf-8"))
        if isinstance(payload, dict):
            combined.update(payload)
    return normalize_transport_query(combined)


class TransportCall(TypedDict):
    method: str
    url: str
    headers: dict[str, str]
    query: dict[str, object]
    body: bytes | None
    timeout_seconds: float | None


def json_response(payload: dict[str, object]) -> HttpResponse:
    return HttpResponse(
        status_code=200,
        body=json.dumps(payload).encode("utf-8"),
        content_type="application/json",
    )


class RecordingTransport:
    def __init__(self, responses: dict[tuple[str, str, tuple[tuple[str, object], ...]], HttpResponse]) -> None:
        self.responses = {
            (method, url, normalize_transport_query(dict(query))): response
            for method, url, query, response in (
                (method, url, query, response) for (method, url, query), response in responses.items()
            )
        }
        self.calls: list[TransportCall] = []
        self._lock = Lock()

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
        normalized_query = normalize_transport_query(query)
        with self._lock:
            self.calls.append(
                {
                    "method": method,
                    "url": url,
                    "headers": headers,
                    "query": dict(query or {}),
                    "body": body,
                    "timeout_seconds": timeout_seconds,
                }
            )
            return self.responses[(method, url, normalized_query)]


class SequenceTransport:
    def __init__(
        self,
        responses: dict[tuple[str, str, tuple[tuple[str, object], ...]], list[HttpResponse | Exception]],
    ) -> None:
        self.responses = {
            (method, url, normalize_transport_query(dict(query))): list(values)
            for method, url, query, values in (
                (method, url, query, values) for (method, url, query), values in responses.items()
            )
        }
        self.calls: list[TransportCall] = []
        self._lock = Lock()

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
        normalized_query = normalize_transport_query(query)
        with self._lock:
            self.calls.append(
                {
                    "method": method,
                    "url": url,
                    "headers": headers,
                    "query": dict(query or {}),
                    "body": body,
                    "timeout_seconds": timeout_seconds,
                }
            )
            sequence = self.responses[(method, url, normalized_query)]
            result = sequence.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class BodyAwareSequenceTransport:
    """Like SequenceTransport, but the lookup key includes POST body fields."""

    def __init__(
        self,
        responses: dict[tuple[str, str, tuple[tuple[str, object], ...]], list[HttpResponse]],
    ) -> None:
        self.responses = {
            (method, url, normalize_transport_query(dict(query))): list(values)
            for method, url, query, values in (
                (method, url, query, values) for (method, url, query), values in responses.items()
            )
        }
        self.calls: list[dict[str, object]] = []
        self._lock = Lock()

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
        normalized_query = normalize_transport_request(query, body)
        with self._lock:
            self.calls.append(
                {
                    "method": method,
                    "url": url,
                    "headers": headers,
                    "query": dict(query or {}),
                    "body": body,
                    "timeout_seconds": timeout_seconds,
                }
            )
            sequence = self.responses[(method, url, normalized_query)]
            return sequence.pop(0)


class BarrierTransport:
    def __init__(
        self,
        responses: dict[tuple[str, str, tuple[tuple[str, object], ...]], HttpResponse],
        *,
        barrier_urls: set[str],
    ) -> None:
        self.responses = {
            (method, url, normalize_transport_query(dict(query))): response
            for method, url, query, response in (
                (method, url, query, response) for (method, url, query), response in responses.items()
            )
        }
        self.barrier_urls = barrier_urls
        self.calls: list[TransportCall] = []
        self._barrier = Barrier(2)
        self._lock = Lock()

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
        normalized_query = normalize_transport_query(query)
        with self._lock:
            self.calls.append(
                {
                    "method": method,
                    "url": url,
                    "headers": headers,
                    "query": dict(query or {}),
                    "body": body,
                    "timeout_seconds": timeout_seconds,
                }
            )
            response = self.responses[(method, url, normalized_query)]

        if url in self.barrier_urls:
            try:
                self._barrier.wait(timeout=1.0)
            except BrokenBarrierError as exc:
                raise AssertionError("Expected concurrent requests to run in parallel.") from exc

        return response


class ExactSequenceTransport:
    def __init__(
        self,
        responses: dict[tuple[str, str, tuple[tuple[str, object], ...]], list[HttpResponse | Exception]],
    ) -> None:
        self.responses = {key: list(values) for key, values in responses.items()}
        self.calls: list[dict[str, object]] = []
        self._lock = Lock()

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
        normalized_query = tuple(sorted((query or {}).items()))
        with self._lock:
            self.calls.append(
                {
                    "method": method,
                    "url": url,
                    "headers": headers,
                    "query": dict(query or {}),
                    "body": body,
                    "timeout_seconds": timeout_seconds,
                }
            )
            sequence = self.responses[(method, url, normalized_query)]
            result = sequence.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

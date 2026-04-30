from __future__ import annotations

from typing import Protocol
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class HttpTransport(Protocol):
    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
    ) -> tuple[int, bytes]:
        ...


class UrlLibHttpTransport:
    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
    ) -> tuple[int, bytes]:
        request = Request(url=url, method=method, headers=headers, data=body)
        try:
            with urlopen(request, timeout=30.0) as response:
                return response.status, response.read()
        except HTTPError as exc:
            return exc.code, exc.read()
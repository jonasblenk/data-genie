from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import json
import math
import re
import socket
from time import sleep
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from data_genie_shared.config_refs import ConfigReferenceError, resolve_float_value, resolve_string_value
from data_genie_shared.parsing import read_string as _read_string

OPENAI_EMBEDDING_MAX_BATCH_ITEMS = 32
OPENAI_EMBEDDING_MAX_BATCH_CHARS = 50_000
OPENAI_EMBEDDING_MAX_ATTEMPTS = 2
OPENAI_EMBEDDING_RETRY_DELAY_SECONDS = 0.5
EMBEDDING_VECTOR_DIMENSIONS = 256
EMBEDDING_SETTING_KEY = "embedding.runtime_config.v1"


class EmbeddingProvider(Protocol):
    @property
    def model_id(self) -> str:
        ...

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        ...


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status_code: int
    body: bytes


class HttpTransport(Protocol):
    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout_seconds: float,
    ) -> HttpResponse:
        ...


class EmbeddingSettingsSource(Protocol):
    def get_embedding_settings_value_json(self) -> dict[str, object] | None:
        ...


class UrlLibHttpTransport:
    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout_seconds: float,
    ) -> HttpResponse:
        request = Request(url=url, method=method, headers=headers, data=body)
        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                return HttpResponse(status_code=response.status, body=response.read())
        except HTTPError as exc:
            return HttpResponse(status_code=exc.code, body=exc.read())


@dataclass(frozen=True, slots=True)
class DeterministicEmbeddingProvider:
    dimensions: int
    model_name: str = "hash-v1"

    @property
    def model_id(self) -> str:
        return self.model_name

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [_embed_text_deterministically(text, dimensions=self.dimensions) for text in texts]


@dataclass(frozen=True, slots=True)
class DisabledEmbeddingProvider:
    reason: str = "Embedding provider is not configured."

    @property
    def model_id(self) -> str:
        return "disabled"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        raise RuntimeError(self.reason)


@dataclass(slots=True)
class OpenAIEmbeddingProvider:
    api_key: str
    base_url: str
    model_name: str
    dimensions: int
    timeout_seconds: float
    transport: HttpTransport
    sleep_fn: Callable[[float], None] = sleep

    @property
    def model_id(self) -> str:
        return self.model_name

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        embeddings: list[list[float]] = []
        for batch in _iter_openai_embedding_batches(texts):
            body = json.dumps(
                {
                    "model": self.model_name,
                    "input": batch,
                    "dimensions": self.dimensions,
                }
            ).encode("utf-8")
            response = self._request_with_retry(body=body)
            if response.status_code >= 400:
                error_text = response.body.decode("utf-8", errors="replace").strip()
                if len(error_text) > 400:
                    error_text = f"{error_text[:400]}..."
                raise RuntimeError(
                    f"OpenAI embeddings request failed with status={response.status_code}: {error_text}"
                )

            payload = json.loads(response.body.decode("utf-8"))
            if not isinstance(payload, dict):
                raise RuntimeError("OpenAI embeddings response must be a JSON object.")
            data = payload.get("data")
            if not isinstance(data, list):
                raise RuntimeError("OpenAI embeddings response did not include data.")
            for item in data:
                if not isinstance(item, dict):
                    raise RuntimeError("OpenAI embeddings response item must be an object.")
                embedding = item.get("embedding")
                if not isinstance(embedding, list):
                    raise RuntimeError("OpenAI embeddings response item missing embedding.")
                embeddings.append([float(value) for value in embedding])
        return embeddings

    def _request_with_retry(self, *, body: bytes) -> HttpResponse:
        transient_error: Exception | None = None
        for attempt in range(1, OPENAI_EMBEDDING_MAX_ATTEMPTS + 1):
            try:
                response = self.transport.request(
                    method="POST",
                    url=f"{self.base_url.rstrip('/')}/embeddings",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    body=body,
                    timeout_seconds=self.timeout_seconds,
                )
                if response.status_code == 429 and attempt < OPENAI_EMBEDDING_MAX_ATTEMPTS:
                    self.sleep_fn(OPENAI_EMBEDDING_RETRY_DELAY_SECONDS)
                    continue
                return response
            except (URLError, TimeoutError, ConnectionError, OSError, socket.timeout) as exc:
                transient_error = exc
                if attempt >= OPENAI_EMBEDDING_MAX_ATTEMPTS:
                    break
        assert transient_error is not None
        raise RuntimeError(f"OpenAI embeddings transport failed after retry: {transient_error}") from transient_error


@dataclass(frozen=True, slots=True)
class ResolvedEmbeddingProviderConfiguration:
    provider_id: str
    model_id: str | None
    api_key: str | None
    base_url: str | None
    dimensions: int
    timeout_seconds: float


def build_repository_embedding_provider(
    settings_source: EmbeddingSettingsSource | None,
) -> EmbeddingProvider:
    if settings_source is None:
        return DisabledEmbeddingProvider()

    value_json = settings_source.get_embedding_settings_value_json()
    if not value_json:
        return DisabledEmbeddingProvider()

    try:
        configuration = resolve_embedding_provider_configuration(value_json)
    except RuntimeError:
        return DisabledEmbeddingProvider()
    return build_embedding_provider_from_configuration(configuration)


def resolve_embedding_provider_configuration(
    value_json: dict[str, object],
) -> ResolvedEmbeddingProviderConfiguration:
    try:
        provider_id = resolve_string_value(value_json.get("provider_id")) or "disabled"
        timeout_seconds = resolve_float_value(value_json.get("timeout_seconds")) or 30.0
        model_id = resolve_string_value(value_json.get("model_id"))
        base_url = resolve_string_value(value_json.get("base_url"))
        api_key_value = resolve_string_value(value_json.get("api_key"))
    except ConfigReferenceError as exc:
        raise RuntimeError(str(exc)) from exc
    if provider_id == "disabled":
        return ResolvedEmbeddingProviderConfiguration(
            provider_id=provider_id,
            model_id=None,
            api_key=None,
            base_url=None,
            dimensions=EMBEDDING_VECTOR_DIMENSIONS,
            timeout_seconds=timeout_seconds,
        )

    secret = _resolve_embedding_secret(
        database_value=_read_string(value_json.get("api_key")),
        provider_id=provider_id,
        database_fallback=api_key_value,
    )
    if provider_id == "openai" and not secret:
        raise RuntimeError("Embedding provider secret is unavailable.")

    if provider_id == "openai" and model_id is None:
        raise RuntimeError("Embedding model is unavailable.")

    return ResolvedEmbeddingProviderConfiguration(
        provider_id=provider_id,
        model_id=model_id,
        api_key=secret,
        base_url=base_url or _default_embedding_base_url(provider_id),
        dimensions=EMBEDDING_VECTOR_DIMENSIONS,
        timeout_seconds=timeout_seconds,
    )


def build_embedding_provider_from_configuration(
    configuration: ResolvedEmbeddingProviderConfiguration,
) -> EmbeddingProvider:
    provider = configuration.provider_id.strip().lower()
    if provider == "disabled":
        return DisabledEmbeddingProvider()
    if provider == "openai":
        api_key = configuration.api_key
        if not api_key:
            raise RuntimeError("Embedding provider 'openai' requires an API key.")
        model = configuration.model_id or "text-embedding-3-small"
        return OpenAIEmbeddingProvider(
            api_key=api_key,
            base_url=configuration.base_url or "https://api.openai.com/v1",
            model_name=model,
            dimensions=max(configuration.dimensions, 8),
            timeout_seconds=configuration.timeout_seconds,
            transport=UrlLibHttpTransport(),
        )
    return DeterministicEmbeddingProvider(
        dimensions=max(configuration.dimensions, 8),
        model_name=configuration.model_id or "hash-v1",
    )


def _embed_text_deterministically(text: str, *, dimensions: int) -> list[float]:
    normalized_text = text.strip().lower()
    tokens = re.findall(r"[a-z0-9:_-]+", normalized_text)
    if not tokens and normalized_text:
        tokens = [normalized_text]
    if not tokens:
        return [0.0] * dimensions

    vector = [0.0] * dimensions
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        for byte_index, byte in enumerate(digest):
            dimension = (byte + byte_index * 31) % dimensions
            sign = 1.0 if ((byte + len(token) + byte_index) % 2 == 0) else -1.0
            vector[dimension] += sign

    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        return [0.0] * dimensions
    return [value / norm for value in vector]


def _iter_openai_embedding_batches(texts: list[str]) -> list[list[str]]:
    batches: list[list[str]] = []
    current_batch: list[str] = []
    current_chars = 0
    for text in texts:
        text_chars = len(text)
        exceeds_item_limit = len(current_batch) >= OPENAI_EMBEDDING_MAX_BATCH_ITEMS
        exceeds_char_limit = current_batch and (current_chars + text_chars) > OPENAI_EMBEDDING_MAX_BATCH_CHARS
        if exceeds_item_limit or exceeds_char_limit:
            batches.append(current_batch)
            current_batch = []
            current_chars = 0
        current_batch.append(text)
        current_chars += text_chars
    if current_batch:
        batches.append(current_batch)
    return batches


def _resolve_embedding_secret(
    *,
    database_value: str | None,
    provider_id: str,
    database_fallback: str | None = None,
) -> str | None:
    if database_fallback:
        return database_fallback
    if database_value:
        return database_value
    return None


def _default_embedding_base_url(provider_id: str) -> str | None:
    if provider_id == "disabled":
        return None
    return "https://api.openai.com/v1"

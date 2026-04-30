from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import json
import math
import re
from time import sleep
from typing import Protocol
from urllib.error import HTTPError
from urllib.request import Request, urlopen

OPENAI_EMBEDDING_MAX_BATCH_ITEMS = 32
OPENAI_EMBEDDING_MAX_BATCH_CHARS = 50_000
OPENAI_EMBEDDING_MAX_ATTEMPTS = 2
OPENAI_EMBEDDING_RETRY_DELAY_SECONDS = 0.5
EMBEDDING_VECTOR_DIMENSIONS = 256


class EmbeddingProvider(Protocol):
    @property
    def model_id(self) -> str:
        ...

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        ...

    def embed_query(self, text: str) -> list[float]:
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

    def embed_query(self, text: str) -> list[float]:
        return _embed_text_deterministically(text, dimensions=self.dimensions)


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

    def embed_query(self, text: str) -> list[float]:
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

    def embed_query(self, text: str) -> list[float]:
        embeddings = self.embed_texts([text])
        return embeddings[0] if embeddings else []

    def _request_with_retry(self, *, body: bytes) -> HttpResponse:
        for attempt in range(1, OPENAI_EMBEDDING_MAX_ATTEMPTS + 1):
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
        raise RuntimeError("OpenAI embeddings request retry loop exited unexpectedly.")


@dataclass(frozen=True, slots=True)
class ResolvedEmbeddingProviderConfiguration:
    provider_id: str
    model_id: str | None
    api_key: str | None
    base_url: str | None
    dimensions: int
    timeout_seconds: float


def build_embedding_provider_from_configuration(
    configuration: ResolvedEmbeddingProviderConfiguration,
) -> EmbeddingProvider:
    provider = configuration.provider_id.strip().lower()
    if provider == "disabled":
        return DisabledEmbeddingProvider()
    if provider in {"openai", "openrouter"}:
        api_key = configuration.api_key
        if not api_key:
            raise RuntimeError(f"Embedding provider '{provider}' requires an API key.")
        model = configuration.model_id or (
            "openai/text-embedding-3-small" if provider == "openrouter" else "text-embedding-3-small"
        )
        return OpenAIEmbeddingProvider(
            api_key=api_key,
            base_url=configuration.base_url or (
                "https://openrouter.ai/api/v1" if provider == "openrouter" else "https://api.openai.com/v1"
            ),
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
    tokens = re.findall(r"[^\W_]+(?:[:_-][^\W_]+)*", normalized_text, flags=re.UNICODE)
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

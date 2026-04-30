import json

from app.embeddings import (
    EMBEDDING_VECTOR_DIMENSIONS,
    HttpResponse,
    OpenAIEmbeddingProvider,
    ResolvedEmbeddingProviderConfiguration,
    build_embedding_provider_from_configuration,
)


class RecordingTransport:
    def __init__(self) -> None:
        self.body: bytes | None = None
        self.bodies: list[bytes] = []

    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout_seconds: float,
    ) -> HttpResponse:
        self.body = body
        assert body is not None
        self.bodies.append(body)
        payload = json.loads(body.decode("utf-8"))
        inputs = payload["input"]
        return HttpResponse(
            status_code=200,
            body=json.dumps(
                {
                    "data": [
                        {"embedding": [0.1, 0.2, 0.3]}
                        for _ in inputs
                    ]
                }
            ).encode("utf-8"),
        )


def test_build_embedding_provider_from_configuration_uses_schema_dimensions() -> None:
    provider = build_embedding_provider_from_configuration(
        ResolvedEmbeddingProviderConfiguration(
            provider_id="openai",
            model_id=None,
            api_key="test-key",
            base_url=None,
            dimensions=EMBEDDING_VECTOR_DIMENSIONS,
            timeout_seconds=30.0,
        )
    )

    assert isinstance(provider, OpenAIEmbeddingProvider)
    assert provider.dimensions == EMBEDDING_VECTOR_DIMENSIONS


def test_build_embedding_provider_from_configuration_supports_openrouter_defaults() -> None:
    provider = build_embedding_provider_from_configuration(
        ResolvedEmbeddingProviderConfiguration(
            provider_id="openrouter",
            model_id=None,
            api_key="test-key",
            base_url=None,
            dimensions=EMBEDDING_VECTOR_DIMENSIONS,
            timeout_seconds=30.0,
        )
    )

    assert isinstance(provider, OpenAIEmbeddingProvider)
    assert provider.base_url == "https://openrouter.ai/api/v1"
    assert provider.model_name == "openai/text-embedding-3-small"


def test_openai_embedding_provider_sends_configured_dimensions() -> None:
    transport = RecordingTransport()
    provider = OpenAIEmbeddingProvider(
        api_key="test-key",
        base_url="https://api.openai.com/v1",
        model_name="text-embedding-3-small",
        dimensions=EMBEDDING_VECTOR_DIMENSIONS,
        timeout_seconds=30.0,
        transport=transport,
    )

    provider.embed_texts(["hello"])

    assert transport.body is not None
    payload = json.loads(transport.body.decode("utf-8"))
    assert payload["dimensions"] == EMBEDDING_VECTOR_DIMENSIONS


def test_openai_embedding_provider_batches_large_requests() -> None:
    transport = RecordingTransport()
    provider = OpenAIEmbeddingProvider(
        api_key="test-key",
        base_url="https://api.openai.com/v1",
        model_name="text-embedding-3-small",
        dimensions=EMBEDDING_VECTOR_DIMENSIONS,
        timeout_seconds=30.0,
        transport=transport,
    )

    embeddings = provider.embed_texts([f"chunk-{index}" for index in range(40)])

    assert len(embeddings) == 40
    assert len(transport.bodies) == 2


class RateLimitedThenSuccessTransport:
    def __init__(self) -> None:
        self.calls = 0

    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout_seconds: float,
    ) -> HttpResponse:
        self.calls += 1
        if self.calls == 1:
            return HttpResponse(status_code=429, body=b'{"error":"rate_limit"}')
        assert body is not None
        payload = json.loads(body.decode("utf-8"))
        inputs = payload["input"]
        return HttpResponse(
            status_code=200,
            body=json.dumps(
                {
                    "data": [
                        {"embedding": [0.1, 0.2, 0.3]}
                        for _ in inputs
                    ]
                }
            ).encode("utf-8"),
        )


def test_openai_embedding_provider_retries_rate_limits_after_500ms() -> None:
    transport = RateLimitedThenSuccessTransport()
    sleep_calls: list[float] = []
    provider = OpenAIEmbeddingProvider(
        api_key="test-key",
        base_url="https://api.openai.com/v1",
        model_name="text-embedding-3-small",
        dimensions=EMBEDDING_VECTOR_DIMENSIONS,
        timeout_seconds=30.0,
        transport=transport,
        sleep_fn=lambda seconds: sleep_calls.append(seconds),
    )

    embeddings = provider.embed_texts(["hello"])

    assert len(embeddings) == 1
    assert transport.calls == 2
    assert sleep_calls == [0.5]

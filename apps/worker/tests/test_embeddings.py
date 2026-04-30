import json

from app.embeddings import (
    DisabledEmbeddingProvider,
    DeterministicEmbeddingProvider,
    EMBEDDING_VECTOR_DIMENSIONS,
    HttpResponse,
    OpenAIEmbeddingProvider,
    ResolvedEmbeddingProviderConfiguration,
    build_embedding_provider_from_configuration,
    build_repository_embedding_provider,
)
from tests.in_memory_repository import InMemorySyncRepository


def test_build_embedding_provider_from_configuration_uses_openai_small_model_by_default() -> None:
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
    assert provider.model_id == "text-embedding-3-small"
    assert provider.dimensions == EMBEDDING_VECTOR_DIMENSIONS


def test_build_embedding_provider_from_configuration_uses_explicit_api_key() -> None:
    provider = build_embedding_provider_from_configuration(
        ResolvedEmbeddingProviderConfiguration(
            provider_id="openai",
            model_id="text-embedding-3-small",
            api_key="embedding-key",
            base_url=None,
            dimensions=EMBEDDING_VECTOR_DIMENSIONS,
            timeout_seconds=30.0,
        )
    )

    assert isinstance(provider, OpenAIEmbeddingProvider)
    assert provider.api_key == "embedding-key"


def test_build_repository_embedding_provider_uses_database_runtime_configuration() -> None:
    repository = InMemorySyncRepository(
        embedding_settings_value_json={
            "provider_id": "openai",
            "api_key": "db-embedding-key",
            "base_url": "https://api.openai.com/v1",
            "model_id": "text-embedding-3-small",
            "timeout_seconds": 12,
        }
    )

    provider = build_repository_embedding_provider(repository)

    assert isinstance(provider, OpenAIEmbeddingProvider)
    assert provider.api_key == "db-embedding-key"
    assert provider.model_id == "text-embedding-3-small"
    assert provider.timeout_seconds == 12


def test_build_repository_embedding_provider_resolves_env_references(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_TEST_EMBED_PROVIDER", "openai")
    monkeypatch.setenv("DATA_GENIE_TEST_EMBED_API_KEY", "env-embedding-key")
    monkeypatch.setenv("DATA_GENIE_TEST_EMBED_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("DATA_GENIE_TEST_EMBED_MODEL", "text-embedding-3-small")
    monkeypatch.setenv("DATA_GENIE_TEST_EMBED_TIMEOUT", "21")
    repository = InMemorySyncRepository(
        embedding_settings_value_json={
            "provider_id": "env:DATA_GENIE_TEST_EMBED_PROVIDER",
            "api_key": "env:DATA_GENIE_TEST_EMBED_API_KEY",
            "base_url": "env:DATA_GENIE_TEST_EMBED_BASE_URL",
            "model_id": "env:DATA_GENIE_TEST_EMBED_MODEL",
            "timeout_seconds": "env:DATA_GENIE_TEST_EMBED_TIMEOUT",
        }
    )

    provider = build_repository_embedding_provider(repository)

    assert isinstance(provider, OpenAIEmbeddingProvider)
    assert provider.api_key == "env-embedding-key"
    assert provider.base_url == "https://api.openai.com/v1"
    assert provider.model_id == "text-embedding-3-small"
    assert provider.timeout_seconds == 21.0


def test_build_repository_embedding_provider_falls_back_to_default_settings_without_database_config() -> None:
    provider = build_repository_embedding_provider(InMemorySyncRepository())

    assert isinstance(provider, DisabledEmbeddingProvider)
    assert provider.model_id == "disabled"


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

    texts = [f"chunk-{index}" for index in range(40)]
    embeddings = provider.embed_texts(texts)

    assert len(embeddings) == 40
    assert len(transport.bodies) == 2
    first_payload = json.loads(transport.bodies[0].decode("utf-8"))
    second_payload = json.loads(transport.bodies[1].decode("utf-8"))
    assert len(first_payload["input"]) == 32
    assert len(second_payload["input"]) == 8


class RetryThenSuccessTransport:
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
            raise ConnectionResetError(104, "Connection reset by peer")
        assert body is not None
        payload = json.loads(body.decode("utf-8"))
        return HttpResponse(
            status_code=200,
            body=json.dumps(
                {"data": [{"embedding": [0.1, 0.2, 0.3]} for _ in payload["input"]]}
            ).encode("utf-8"),
        )


def test_openai_embedding_provider_retries_transient_transport_errors() -> None:
    transport = RetryThenSuccessTransport()
    provider = OpenAIEmbeddingProvider(
        api_key="test-key",
        base_url="https://api.openai.com/v1",
        model_name="text-embedding-3-small",
        dimensions=EMBEDDING_VECTOR_DIMENSIONS,
        timeout_seconds=30.0,
        transport=transport,
    )

    embeddings = provider.embed_texts(["hello"])

    assert len(embeddings) == 1
    assert transport.calls == 2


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
            return HttpResponse(
                status_code=429,
                body=b'{"error":"rate_limit"}',
            )
        assert body is not None
        payload = json.loads(body.decode("utf-8"))
        return HttpResponse(
            status_code=200,
            body=json.dumps(
                {"data": [{"embedding": [0.1, 0.2, 0.3]} for _ in payload["input"]]}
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

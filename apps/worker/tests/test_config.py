from app.config import get_settings


def test_settings_read_source_request_defaults_from_env(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_SOURCE_REQUEST_TIMEOUT_SECONDS", "12.5")
    monkeypatch.setenv("DATA_GENIE_SOURCE_REQUEST_MAX_RETRIES", "4")
    monkeypatch.setenv("DATA_GENIE_SOURCE_REQUEST_BACKOFF_SECONDS", "0.75")
    monkeypatch.setenv("DATA_GENIE_SOURCE_REQUEST_MAX_BACKOFF_SECONDS", "9.0")
    get_settings.cache_clear()

    try:
        settings = get_settings()
    finally:
        get_settings.cache_clear()

    assert settings.source_request_timeout_seconds == 12.5
    assert settings.source_request_max_retries == 4
    assert settings.source_request_backoff_seconds == 0.75
    assert settings.source_request_max_backoff_seconds == 9.0


def test_settings_read_worker_drain_shared_secret_from_env(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GENIE_WORKER_DRAIN_SHARED_SECRET", "worker-secret")
    get_settings.cache_clear()

    try:
        settings = get_settings()
    finally:
        get_settings.cache_clear()

    assert settings.worker_drain_shared_secret == "worker-secret"

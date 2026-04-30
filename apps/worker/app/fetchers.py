from __future__ import annotations

from collections.abc import Callable

from app.connectors.common import (
    ConnectorFetcher,
    ConnectorRequestContext,
    FetchBatchHandler,
    FetchProgressHandler,
    FetchResult,
    HttpResponse,
    HttpTransport,
)
from app.repository import ConnectorRecord
from app.secrets import SecretResolver
from data_genie_plugin_base import ConnectorType


class DefaultConnectorFetcher:
    def __init__(
        self,
        *,
        secret_resolver: SecretResolver | None = None,
        transport: HttpTransport | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        persist_connector_credential: Callable[[ConnectorRecord, str], None] | None = None,
    ) -> None:
        from data_genie_plugin_base.worker_runtime import get_plugin_registry

        runtime = ConnectorRequestContext(
            secret_resolver=secret_resolver,
            transport=transport,
            sleep_fn=sleep_fn,
            persist_connector_credential=persist_connector_credential,
        )
        self._fetchers_by_connector_type: dict[ConnectorType, ConnectorFetcher] = {
            plugin.connector_type: plugin.build_fetcher(runtime)
            for plugin in get_plugin_registry().list_plugins()
        }

    def fetch(
        self,
        connector: ConnectorRecord,
        *,
        cursor_token: str | None,
        cursor_state: dict[str, object] | None = None,
        batch_handler: FetchBatchHandler | None = None,
        progress_handler: FetchProgressHandler | None = None,
    ) -> FetchResult:
        fetcher = self._fetchers_by_connector_type.get(connector.connector_type)
        if fetcher is None:
            raise ValueError(f"Unsupported connector type: {connector.connector_type}")
        return fetcher.fetch(
            connector,
            cursor_token=cursor_token,
            cursor_state=cursor_state,
            batch_handler=batch_handler,
            progress_handler=progress_handler,
        )


def build_default_connector_fetcher(
    *,
    persist_connector_credential: Callable[[ConnectorRecord, str], None] | None = None,
) -> ConnectorFetcher:
    return DefaultConnectorFetcher(
        persist_connector_credential=persist_connector_credential,
    )

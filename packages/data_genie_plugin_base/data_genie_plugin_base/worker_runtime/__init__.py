from data_genie_plugin_base.worker_runtime.registry import WorkerPluginRegistry

_plugin_registry: WorkerPluginRegistry | None = None


def get_plugin_registry() -> WorkerPluginRegistry:
    global _plugin_registry
    if _plugin_registry is None:
        from data_genie_plugin_base.worker_runtime.loader import load_plugin_registry

        _plugin_registry = load_plugin_registry()
    return _plugin_registry


__all__ = ["WorkerPluginRegistry", "get_plugin_registry"]

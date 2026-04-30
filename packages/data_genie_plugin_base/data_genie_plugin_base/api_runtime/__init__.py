from data_genie_plugin_base.api_runtime.registry import PluginRegistry

_plugin_registry: PluginRegistry | None = None


def get_plugin_registry() -> PluginRegistry:
    global _plugin_registry
    if _plugin_registry is None:
        from data_genie_plugin_base.api_runtime.loader import load_plugin_registry

        _plugin_registry = load_plugin_registry()
    return _plugin_registry


__all__ = ["PluginRegistry", "get_plugin_registry"]

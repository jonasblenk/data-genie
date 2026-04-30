from __future__ import annotations

import logging
from importlib.metadata import entry_points

from data_genie_plugin_base.api_runtime.registry import PluginRegistry

logger = logging.getLogger("data_genie_plugin_base")

API_PLUGIN_ENTRY_POINT_GROUP = "data_genie.api_plugins"


def load_plugin_registry() -> PluginRegistry:
    registry = PluginRegistry()
    for ep in entry_points(group=API_PLUGIN_ENTRY_POINT_GROUP):
        try:
            plugin = ep.load()
            registry.register(plugin)
            logger.debug("Loaded API plugin from entry point %s", ep.name)
        except Exception:
            logger.exception("Failed to load API plugin from entry point %s", ep.name)
    return registry

from __future__ import annotations

import logging
from importlib.metadata import entry_points

from data_genie_plugin_base.worker_runtime.registry import WorkerPluginRegistry

logger = logging.getLogger("data_genie_plugin_base")

WORKER_PLUGIN_ENTRY_POINT_GROUP = "data_genie.worker_plugins"


def load_plugin_registry() -> WorkerPluginRegistry:
    registry = WorkerPluginRegistry()
    for ep in entry_points(group=WORKER_PLUGIN_ENTRY_POINT_GROUP):
        try:
            plugin = ep.load()
            registry.register(plugin)
            logger.debug("Loaded worker plugin from entry point %s", ep.name)
        except Exception:
            logger.exception("Failed to load worker plugin from entry point %s", ep.name)
    return registry

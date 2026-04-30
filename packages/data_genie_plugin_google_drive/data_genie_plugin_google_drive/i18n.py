from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files


@lru_cache(maxsize=1)
def load_i18n_catalog() -> dict[str, object]:
    base = files("data_genie_plugin_google_drive").joinpath("i18n")
    catalog: dict[str, object] = {}
    for locale in ("en", "de"):
        with base.joinpath(f"{locale}.json").open("r", encoding="utf-8") as handle:
            catalog[locale] = json.load(handle)
    return catalog

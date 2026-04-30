from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class CompatBaseModel(BaseModel):
    """Pydantic model with lightweight dict-style compatibility for legacy call sites."""

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and hasattr(self, key)

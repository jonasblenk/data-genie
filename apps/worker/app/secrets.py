from __future__ import annotations

import os
from dataclasses import dataclass, field

from data_genie_shared.config_refs import parse_env_reference


class SecretResolver:
    def resolve(self, env_ref: str) -> str:
        raise NotImplementedError


class EnvironmentSecretResolver(SecretResolver):
    def resolve(self, env_ref: str) -> str:
        env_var = parse_env_reference(env_ref)
        if env_var is None:
            raise ValueError(f"Credential env_ref must use env:VAR_NAME, got {env_ref!r}.")
        value = os.getenv(env_var)
        if value:
            return value

        raise ValueError(f"Secret value is not available for env_ref={env_ref!r}.")


@dataclass(slots=True)
class StaticSecretResolver(SecretResolver):
    secrets: dict[str, str] = field(default_factory=dict)

    def resolve(self, env_ref: str) -> str:
        if env_ref not in self.secrets:
            raise ValueError(f"Secret value is not available for env_ref={env_ref!r}.")
        return self.secrets[env_ref]

from __future__ import annotations

from typing import Mapping, TypedDict

from fastapi import HTTPException, status

from app.approvals.secrets import EnvironmentSecretResolver
from app.db.models import ConnectorCredential
from data_genie_plugin_base import ConnectorType
from data_genie_plugin_base.api_runtime import get_plugin_registry
from data_genie_shared.parsing import read_string as _read_string


class NormalizedConnectorCredential(TypedDict):
    auth_kind: str
    env_ref: str | None
    value: str | None


def validate_connector_credential(
    *,
    connector_type: ConnectorType,
    credential: Mapping[str, str | None] | None,
    require_credential: bool = False,
) -> NormalizedConnectorCredential | None:
    metadata = get_plugin_registry().get_by_connector_type(connector_type).metadata
    if require_credential and metadata.auth.kind == "credential" and credential is None:
        required_auth_kinds = ", ".join(metadata.supported_auth_kinds) if metadata.supported_auth_kinds else "credentials"
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{metadata.label} connectors require {required_auth_kinds} credentials.",
        )

    if credential is None:
        return None

    auth_kind = _read_string(credential.get("auth_kind"))
    env_ref = _read_string(credential.get("env_ref"))
    value = _read_string(credential.get("value"))

    if auth_kind is None or (env_ref is None and value is None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Connector credentials must include auth_kind and a credential value.",
        )

    supported_auth_kinds = metadata.supported_auth_kinds
    if auth_kind not in supported_auth_kinds:
        supported_kinds_detail = ", ".join(supported_auth_kinds) if supported_auth_kinds else "no credential types"
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Connector type {connector_type!r} does not support auth_kind {auth_kind!r}. "
                f"Supported values: {supported_kinds_detail}."
            ),
        )

    if env_ref is not None and not is_env_reference(env_ref):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Connector credential env_ref must use the env:VAR_NAME format.",
        )

    if env_ref is not None and value is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Connector credentials must provide either env_ref or value, not both.",
        )

    return {
        "auth_kind": auth_kind,
        "env_ref": env_ref,
        "value": value,
    }


def require_connector_credential_value(credential: ConnectorCredential) -> str:
    stored_value = _read_string(getattr(credential, "value", None))
    if stored_value:
        return stored_value
    secret_ref = _read_string(getattr(credential, "env_ref", None))
    if secret_ref:
        return EnvironmentSecretResolver().resolve(secret_ref)
    raise ValueError("Connector credential value is unavailable.")


def is_env_reference(value: str | None) -> bool:
    return bool(value and value.strip().startswith("env:"))

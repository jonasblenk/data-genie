from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import jwt
from jwt import ExpiredSignatureError, PyJWKClient, PyJWTError

from app.config import Settings


class OidcVerificationError(RuntimeError):
    def __init__(self, message: str, *, code: str = "token_invalid") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class VerifiedOidcToken:
    subject: str
    email: str
    display_name: str
    profile_image_url: str | None
    group_ids: list[str]
    claims: dict[str, Any]


class OidcTokenVerifier:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._jwk_client: PyJWKClient | None = None
        self._jwks_url: str | None = None

    def verify_bearer_token(self, authorization_header: str | None) -> VerifiedOidcToken | None:
        if not authorization_header:
            return None

        scheme, _, token = authorization_header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            return None

        return self.verify_token(token.strip())

    def verify_token(self, token: str) -> VerifiedOidcToken:
        claims = self._decode_token(token.strip())
        email = _require_claim_string(claims, self.settings.oidc_email_claim)
        return VerifiedOidcToken(
            subject=_require_claim_string(claims, self.settings.oidc_subject_claim),
            email=email,
            display_name=_resolve_display_name(claims, settings=self.settings, email=email),
            profile_image_url=_resolve_profile_image_url(claims),
            group_ids=_read_claim_string_list(claims, self.settings.oidc_groups_claim),
            claims=claims,
        )

    def _decode_token(self, token: str) -> dict[str, Any]:
        audience = self._resolve_audience()
        algorithms = [self.settings.oidc_signing_algorithm]

        try:
            if self.settings.auth_mode == "google_sso":
                signing_key = self._get_signing_key(token, "https://www.googleapis.com/oauth2/v3/certs")
                claims = _normalize_claims(
                    jwt.decode(
                        token,
                        key=signing_key.key,
                        algorithms=algorithms,
                        audience=audience,
                        options={"verify_iss": False},
                    )
                )
                _require_google_issuer(claims)
                _require_google_email_verified(claims)
                _require_google_hosted_domain(claims, self.settings.google_sso_hosted_domain)
                return claims

            if self.settings.oidc_shared_secret:
                return _normalize_claims(
                    jwt.decode(
                        token,
                        key=self.settings.oidc_shared_secret,
                        algorithms=algorithms,
                        audience=audience,
                        issuer=self.settings.oidc_issuer_url,
                    )
                )

            jwks_url = self.settings.oidc_jwks_url
            if not jwks_url:
                raise OidcVerificationError(
                    "DATA_GENIE_OIDC_JWKS_URL is required when shared secret auth is not configured."
                )

            signing_key = self._get_signing_key(token, jwks_url)
            return _normalize_claims(
                jwt.decode(
                    token,
                    key=signing_key.key,
                    algorithms=algorithms,
                    audience=audience,
                    issuer=self.settings.oidc_issuer_url,
                )
            )
        except OidcVerificationError:
            raise
        except ExpiredSignatureError as exc:
            raise OidcVerificationError(
                "OIDC bearer token has expired.",
                code="token_expired",
            ) from exc
        except PyJWTError as exc:
            raise OidcVerificationError(
                "OIDC bearer token could not be verified.",
                code="token_invalid",
            ) from exc
        except Exception as exc:
            raise OidcVerificationError(
                "OIDC bearer token could not be verified.",
                code="token_invalid",
            ) from exc

    def _get_signing_key(self, token: str, jwks_url: str):
        if self._jwk_client is None or self._jwks_url != jwks_url:
            self._jwk_client = PyJWKClient(jwks_url)
            self._jwks_url = jwks_url
        return self._jwk_client.get_signing_key_from_jwt(token)

    def _resolve_audience(self) -> str | None:
        if self.settings.auth_mode == "google_sso":
            audience = (
                self.settings.oidc_audience
                or self.settings.google_sso_client_id
                or self.settings.oidc_client_id
            )
            if not audience:
                raise OidcVerificationError("Google SSO client ID is not configured.")
            return audience
        return self.settings.oidc_audience or self.settings.oidc_client_id


def _normalize_claims(value: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise OidcVerificationError("OIDC token claims must be a JSON object.")
    return value


def _read_claim_string(claims: dict[str, Any], claim_name: str) -> str | None:
    value = claims.get(claim_name)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _require_claim_string(claims: dict[str, Any], claim_name: str) -> str:
    value = _read_claim_string(claims, claim_name)
    if value is None:
        raise OidcVerificationError(f"OIDC token is missing required claim {claim_name!r}.")
    return value


def _resolve_display_name(claims: dict[str, Any], *, settings: Settings, email: str) -> str:
    configured_value = _read_claim_string(claims, settings.oidc_name_claim)
    if settings.auth_mode != "google_sso":
        return configured_value or email

    normalized_email = email.strip().casefold()
    candidates = [
        configured_value,
        _read_claim_string(claims, "name"),
        _join_name_parts(
            _read_claim_string(claims, "given_name"),
            _read_claim_string(claims, "family_name"),
        ),
        _read_claim_string(claims, "given_name"),
        _read_claim_string(claims, "family_name"),
    ]
    for candidate in candidates:
        if candidate is None:
            continue
        if candidate.casefold() == normalized_email:
            continue
        return candidate
    return email


def _join_name_parts(*parts: str | None) -> str | None:
    joined = " ".join(part for part in parts if part)
    return joined or None


def _resolve_profile_image_url(claims: dict[str, Any]) -> str | None:
    for claim_name in ("picture", "avatar_url", "photo"):
        value = _read_claim_string(claims, claim_name)
        if value is not None:
            return value
    return None


def _read_claim_string_list(claims: dict[str, Any], claim_name: str) -> list[str]:
    value = claims.get(claim_name)
    if not isinstance(value, list):
        return []
    items: list[str] = []
    seen: set[str] = set()
    for entry in value:
        if not isinstance(entry, str):
            continue
        normalized = entry.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        items.append(normalized)
    return items


def _require_google_issuer(claims: dict[str, Any]) -> None:
    issuer = _require_claim_string(claims, "iss")
    if issuer not in {"accounts.google.com", "https://accounts.google.com"}:
        raise OidcVerificationError("OIDC bearer token could not be verified.")


def _require_google_email_verified(claims: dict[str, Any]) -> None:
    if claims.get("email_verified") is not True:
        raise OidcVerificationError("Google SSO requires a verified account email address.")


def _require_google_hosted_domain(claims: dict[str, Any], expected_domain: str | None) -> None:
    if not expected_domain:
        return

    normalized_domain = expected_domain.strip().lower()
    hosted_domain = _read_claim_string(claims, "hd")
    if hosted_domain is None or hosted_domain.lower() != normalized_domain:
        raise OidcVerificationError("Google SSO account is not allowed for the configured hosted domain.")

from __future__ import annotations

import logging
from uuid import uuid4

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.auth.service import resolve_current_actor
from app.auth.session_cookie import apply_auth_session_cookie
from app.audit.service import build_request_audit_event
from app.config import get_settings

logger = logging.getLogger("data_genie.api")


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request.state.request_id = str(uuid4())
        actor = resolve_current_actor(
            request=request,
            authorization=request.headers.get("authorization"),
            x_data_genie_user=request.headers.get("x-data-genie-user"),
            x_data_genie_name=request.headers.get("x-data-genie-name"),
            x_data_genie_admin=request.headers.get("x-data-genie-admin"),
            x_data_genie_auditor=request.headers.get("x-data-genie-auditor"),
            x_data_genie_principals=request.headers.get("x-data-genie-principals"),
        )

        response = await call_next(request)
        apply_auth_session_cookie(response=response, request=request, settings=get_settings())
        response.headers["X-Request-ID"] = request.state.request_id

        logger.info(
            "request.completed",
            extra=build_request_audit_event(
                request=request,
                status_code=response.status_code,
                actor_id=None if actor is None else actor.email,
            ),
        )
        return response

from fastapi import FastAPI
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.router import api_router
from app.config import get_settings
from app.middleware import RequestContextMiddleware


def create_application() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs",
        openapi_url="/openapi.json",
    )
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allow_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestContextMiddleware)
    app.include_router(api_router, prefix=settings.api_prefix)

    @app.exception_handler(StarletteHTTPException)
    async def data_genie_http_exception_handler(request, exc: StarletteHTTPException):
        auth_error_code = exc.headers.get("X-Data-Genie-Auth-Error-Code") if exc.headers else None
        if exc.status_code == 401 and auth_error_code:
            return JSONResponse(
                status_code=exc.status_code,
                content={
                    "detail": exc.detail,
                    "auth_error_code": auth_error_code,
                },
                headers=exc.headers,
            )
        return await http_exception_handler(request, exc)

    @app.get("/", tags=["meta"])
    def root() -> dict[str, str]:
        return {"service": settings.app_name, "status": "ok"}

    return app


app = create_application()

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from fastapi import Depends, FastAPI, Header

from app.config import Settings, get_settings
from app.drain import (
    DrainSyncJobsRequest,
    DrainSyncJobsResponse,
    ProcessorFactory,
    build_drain_sync_jobs_response,
    get_processor_factory,
    get_worker_settings,
    require_worker_drain_access,
)
from app.logging_utils import configure_worker_logging
from app.runtime import run_worker_loop
from data_genie_shared.parsing import utcnow as _utcnow


def create_app() -> FastAPI:
    configure_worker_logging(level_name=get_settings().log_level)
    app = FastAPI(title="Data Genie Worker", version="0.1.0")

    @app.get("/health")
    def healthcheck() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/internal/sync/drain", response_model=DrainSyncJobsResponse)
    def drain_sync_jobs(
        payload: DrainSyncJobsRequest,
        _access: None = Depends(require_worker_drain_access),
        processor_factory: ProcessorFactory = Depends(get_processor_factory),
        settings: Settings = Depends(get_worker_settings),
        x_request_id: str | None = Header(default=None),
    ) -> DrainSyncJobsResponse:
        request_id = payload.request_id or x_request_id or f"worker-drain:{uuid4()}"
        started_at = _utcnow()
        return build_drain_sync_jobs_response(
            payload=payload,
            processor_factory=processor_factory,
            settings=settings,
            request_id=request_id,
            started_at=started_at,
            run_worker_loop_fn=run_worker_loop,
            utcnow_fn=_utcnow,
        )

    return app


app = create_app()




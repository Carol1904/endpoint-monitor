from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes.endpoints import router as endpoints_router
from app.core.config import settings
from app.db.base import Base
from app.db.session import engine
from app.models import endpoint as _endpoint_models  # noqa: F401
from app.services.scheduler import EndpointMonitorWorker

worker = EndpointMonitorWorker(poll_interval_seconds=5.0)


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    worker.start()
    try:
        yield
    finally:
        worker.stop()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(endpoints_router, prefix="/api/v1")


@app.get("/health", tags=["Health"])
def healthcheck() -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.app_env,
    }

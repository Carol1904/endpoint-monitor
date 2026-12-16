from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.endpoint import (
    CheckResultResponse,
    EndpointCreate,
    EndpointMetricsResponse,
    EndpointResponse,
    EndpointUpdate,
    IncidentResponse,
)
from app.services.monitor_service import MonitorService

router = APIRouter(prefix="/endpoints", tags=["Endpoints"])


def get_service(db: Session = Depends(get_db)) -> MonitorService:
    return MonitorService(db)


@router.post(
    "",
    response_model=EndpointResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_endpoint(
    payload: EndpointCreate,
    service: MonitorService = Depends(get_service),
) -> EndpointResponse:
    return service.create_endpoint(payload)


@router.get("", response_model=list[EndpointResponse])
def list_endpoints(
    is_active: bool | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    service: MonitorService = Depends(get_service),
) -> list[EndpointResponse]:
    return service.list_endpoints(is_active=is_active, skip=skip, limit=limit)


@router.get("/{endpoint_id}", response_model=EndpointResponse)
def get_endpoint(
    endpoint_id: int,
    service: MonitorService = Depends(get_service),
) -> EndpointResponse:
    return service.get_endpoint_or_404(endpoint_id)


@router.patch("/{endpoint_id}", response_model=EndpointResponse)
def update_endpoint(
    endpoint_id: int,
    payload: EndpointUpdate,
    service: MonitorService = Depends(get_service),
) -> EndpointResponse:
    return service.update_endpoint(endpoint_id, payload)


@router.delete("/{endpoint_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_endpoint(
    endpoint_id: int,
    service: MonitorService = Depends(get_service),
) -> None:
    service.delete_endpoint(endpoint_id)


@router.post(
    "/{endpoint_id}/check",
    response_model=CheckResultResponse,
    status_code=status.HTTP_201_CREATED,
)
def run_endpoint_check(
    endpoint_id: int,
    service: MonitorService = Depends(get_service),
) -> CheckResultResponse:
    return service.run_check(endpoint_id)


@router.get("/{endpoint_id}/checks", response_model=list[CheckResultResponse])
def list_endpoint_checks(
    endpoint_id: int,
    is_success: bool | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    service: MonitorService = Depends(get_service),
) -> list[CheckResultResponse]:
    return service.list_checks(
        endpoint_id,
        is_success=is_success,
        skip=skip,
        limit=limit,
    )


@router.get("/{endpoint_id}/incidents", response_model=list[IncidentResponse])
def list_endpoint_incidents(
    endpoint_id: int,
    status_filter: str | None = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    service: MonitorService = Depends(get_service),
) -> list[IncidentResponse]:
    return service.list_incidents(
        endpoint_id,
        status_filter=status_filter,
        skip=skip,
        limit=limit,
    )


@router.get("/{endpoint_id}/metrics", response_model=EndpointMetricsResponse)
def get_endpoint_metrics(
    endpoint_id: int,
    service: MonitorService = Depends(get_service),
) -> EndpointMetricsResponse:
    return service.get_metrics(endpoint_id)

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.endpoint import CheckResult, Endpoint, Incident
from app.schemas.endpoint import EndpointCreate, EndpointUpdate


class EndpointRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_endpoint(self, payload: EndpointCreate) -> Endpoint:
        endpoint = Endpoint(**payload.model_dump())
        self.db.add(endpoint)
        self.db.commit()
        self.db.refresh(endpoint)
        return endpoint

    def list_endpoints(
        self,
        *,
        is_active: bool | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Endpoint]:
        stmt = select(Endpoint).order_by(Endpoint.id.asc())
        if is_active is not None:
            stmt = stmt.where(Endpoint.is_active == is_active)
        stmt = stmt.offset(skip).limit(limit)
        return list(self.db.scalars(stmt).all())

    def get_endpoint_by_id(self, endpoint_id: int) -> Endpoint | None:
        return self.db.get(Endpoint, endpoint_id)

    def update_endpoint(
        self, endpoint: Endpoint, payload: EndpointUpdate
    ) -> Endpoint:
        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(endpoint, field, value)
        self.db.add(endpoint)
        self.db.commit()
        self.db.refresh(endpoint)
        return endpoint

    def delete_endpoint(self, endpoint: Endpoint) -> None:
        self.db.delete(endpoint)
        self.db.commit()

    def create_check_result(
        self,
        *,
        endpoint_id: int,
        status_code: int | None,
        latency_ms: float | None,
        is_success: bool,
        error_message: str | None,
    ) -> CheckResult:
        check = CheckResult(
            endpoint_id=endpoint_id,
            status_code=status_code,
            latency_ms=latency_ms,
            is_success=is_success,
            error_message=error_message,
        )
        self.db.add(check)
        self.db.commit()
        self.db.refresh(check)
        return check

    def list_check_results(
        self,
        endpoint_id: int,
        *,
        is_success: bool | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[CheckResult]:
        stmt = (
            select(CheckResult)
            .where(CheckResult.endpoint_id == endpoint_id)
            .order_by(CheckResult.checked_at.desc(), CheckResult.id.desc())
        )
        if is_success is not None:
            stmt = stmt.where(CheckResult.is_success == is_success)
        stmt = stmt.offset(skip).limit(limit)
        return list(self.db.scalars(stmt).all())

    def get_open_incident(self, endpoint_id: int) -> Incident | None:
        stmt = (
            select(Incident)
            .where(
                Incident.endpoint_id == endpoint_id,
                Incident.status == "open",
            )
            .order_by(Incident.started_at.desc(), Incident.id.desc())
        )
        return self.db.scalars(stmt).first()

    def create_incident(self, *, endpoint_id: int, reason: str | None) -> Incident:
        incident = Incident(
            endpoint_id=endpoint_id,
            status="open",
            reason=reason,
        )
        self.db.add(incident)
        self.db.commit()
        self.db.refresh(incident)
        return incident

    def resolve_incident(
        self, incident: Incident, *, resolved_at: datetime
    ) -> Incident:
        incident.status = "resolved"
        incident.resolved_at = resolved_at
        self.db.add(incident)
        self.db.commit()
        self.db.refresh(incident)
        return incident

    def list_incidents(
        self,
        endpoint_id: int,
        *,
        status: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Incident]:
        stmt = (
            select(Incident)
            .where(Incident.endpoint_id == endpoint_id)
            .order_by(Incident.started_at.desc(), Incident.id.desc())
        )
        if status is not None:
            stmt = stmt.where(Incident.status == status)
        stmt = stmt.offset(skip).limit(limit)
        return list(self.db.scalars(stmt).all())

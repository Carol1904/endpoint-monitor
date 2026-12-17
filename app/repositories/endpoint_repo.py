from datetime import datetime, timezone

from sqlalchemy import desc, select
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
        stmt = select(Endpoint)
        if is_active is not None:
            stmt = stmt.where(Endpoint.is_active == is_active)
        stmt = stmt.order_by(Endpoint.id.asc()).offset(skip).limit(limit)
        return list(self.db.scalars(stmt).all())

    def get_endpoint(self, endpoint_id: int) -> Endpoint | None:
        return self.db.get(Endpoint, endpoint_id)

    def update_endpoint(self, endpoint: Endpoint, payload: EndpointUpdate) -> Endpoint:
        data = payload.model_dump(exclude_unset=True)
        for field, value in data.items():
            setattr(endpoint, field, value)
        self.db.add(endpoint)
        self.db.commit()
        self.db.refresh(endpoint)
        return endpoint

    def delete_endpoint(self, endpoint: Endpoint) -> None:
        self.db.delete(endpoint)
        self.db.commit()

    def create_check(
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

    def list_checks(
        self,
        endpoint_id: int,
        *,
        is_success: bool | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[CheckResult]:
        stmt = select(CheckResult).where(CheckResult.endpoint_id == endpoint_id)
        if is_success is not None:
            stmt = stmt.where(CheckResult.is_success == is_success)
        stmt = (
            stmt.order_by(desc(CheckResult.checked_at), desc(CheckResult.id))
            .offset(skip)
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def get_open_incident(self, endpoint_id: int) -> Incident | None:
        stmt = (
            select(Incident)
            .where(
                Incident.endpoint_id == endpoint_id,
                Incident.status == "open",
            )
            .order_by(desc(Incident.started_at), desc(Incident.id))
            .limit(1)
        )
        return self.db.scalars(stmt).first()

    def create_incident(self, *, endpoint_id: int, reason: str) -> Incident:
        incident = Incident(
            endpoint_id=endpoint_id,
            status="open",
            reason=reason,
        )
        self.db.add(incident)
        self.db.commit()
        self.db.refresh(incident)
        return incident

    def resolve_incident(self, incident: Incident) -> Incident:
        incident.status = "resolved"
        incident.resolved_at = datetime.now(timezone.utc)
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
        stmt = select(Incident).where(Incident.endpoint_id == endpoint_id)
        if status is not None:
            stmt = stmt.where(Incident.status == status)
        stmt = (
            stmt.order_by(desc(Incident.started_at), desc(Incident.id))
            .offset(skip)
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

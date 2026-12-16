import logging
from time import perf_counter

import httpx
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.endpoint import CheckResult, Endpoint, Incident
from app.repositories.endpoint_repo import EndpointRepository
from app.schemas.endpoint import (
    EndpointCreate,
    EndpointMetricsResponse,
    EndpointUpdate,
)

logger = logging.getLogger(__name__)


class MonitorService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = EndpointRepository(db)

    def create_endpoint(self, payload: EndpointCreate) -> Endpoint:
        return self.repo.create_endpoint(payload)

    def list_endpoints(
        self,
        *,
        is_active: bool | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Endpoint]:
        return self.repo.list_endpoints(
            is_active=is_active,
            skip=skip,
            limit=limit,
        )

    def get_endpoint_or_404(self, endpoint_id: int) -> Endpoint:
        endpoint = self.repo.get_endpoint_by_id(endpoint_id)
        if endpoint is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Endpoint com id {endpoint_id} não encontrado.",
            )
        return endpoint

    def update_endpoint(
        self, endpoint_id: int, payload: EndpointUpdate
    ) -> Endpoint:
        endpoint = self.get_endpoint_or_404(endpoint_id)
        return self.repo.update_endpoint(endpoint, payload)

    def delete_endpoint(self, endpoint_id: int) -> None:
        endpoint = self.get_endpoint_or_404(endpoint_id)
        self.repo.delete_endpoint(endpoint)

    def _dispatch_alert(self, event_type: str, endpoint: Endpoint, detail: str) -> None:
        payload = {
            "event": event_type,
            "endpoint_id": endpoint.id,
            "name": endpoint.name,
            "url": endpoint.url,
            "detail": detail,
        }
        logger.warning(
            "ALERTA [%s] endpoint_id=%s (%s): %s",
            event_type,
            endpoint.id,
            endpoint.url,
            detail,
        )
        if settings.alert_webhook_url:
            try:
                with httpx.Client(timeout=5.0) as client:
                    client.post(settings.alert_webhook_url, json=payload)
            except httpx.HTTPError as exc:
                logger.error(
                    "Falha ao enviar alerta para webhook (%s): %s",
                    settings.alert_webhook_url,
                    exc,
                )

    def _handle_incident_state(
        self, endpoint: Endpoint, is_success: bool, reason: str | None
    ) -> None:
        open_incident = self.repo.get_open_incident(endpoint.id)
        if not is_success:
            if open_incident is None:
                self.repo.create_incident(endpoint_id=endpoint.id, reason=reason)
                self._dispatch_alert(
                    "incident_opened",
                    endpoint,
                    reason or "Falha na verificação do endpoint.",
                )
        else:
            if open_incident is not None:
                check_time = open_incident.started_at
                from datetime import datetime, timezone

                self.repo.resolve_incident(
                    open_incident, resolved_at=datetime.now(timezone.utc)
                )
                self._dispatch_alert(
                    "incident_resolved",
                    endpoint,
                    f"Serviço recuperado após incidente iniciado em {check_time.isoformat()}.",
                )

    def run_check(self, endpoint_id: int) -> CheckResult:
        endpoint = self.get_endpoint_or_404(endpoint_id)
        start = perf_counter()
        status_code: int | None = None
        is_success = False
        error_message: str | None = None

        try:
            with httpx.Client(timeout=endpoint.timeout_seconds) as client:
                response = client.request(endpoint.method, endpoint.url)
                status_code = response.status_code
                is_success = status_code == endpoint.expected_status
                if not is_success:
                    error_message = (
                        f"Status HTTP {status_code} diferente do esperado "
                        f"({endpoint.expected_status})."
                    )
        except httpx.TimeoutException:
            error_message = (
                f"Timeout após {endpoint.timeout_seconds}s ao aceder a {endpoint.url}."
            )
        except httpx.HTTPError as exc:
            error_message = f"Erro de rede/HTTP: {exc}"

        latency_ms = round((perf_counter() - start) * 1000, 2)
        check_result = self.repo.create_check_result(
            endpoint_id=endpoint.id,
            status_code=status_code,
            latency_ms=latency_ms,
            is_success=is_success,
            error_message=error_message,
        )
        self._handle_incident_state(endpoint, is_success, error_message)
        return check_result

    def list_checks(
        self,
        endpoint_id: int,
        *,
        is_success: bool | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[CheckResult]:
        self.get_endpoint_or_404(endpoint_id)
        return self.repo.list_check_results(
            endpoint_id,
            is_success=is_success,
            skip=skip,
            limit=limit,
        )

    def list_incidents(
        self,
        endpoint_id: int,
        *,
        status_filter: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Incident]:
        self.get_endpoint_or_404(endpoint_id)
        return self.repo.list_incidents(
            endpoint_id,
            status=status_filter,
            skip=skip,
            limit=limit,
        )

    def get_metrics(self, endpoint_id: int) -> EndpointMetricsResponse:
        self.get_endpoint_or_404(endpoint_id)
        checks = self.repo.list_check_results(endpoint_id, skip=0, limit=10000)
        total_checks = len(checks)
        successful_checks = sum(1 for item in checks if item.is_success)
        failed_checks = total_checks - successful_checks

        uptime_percentage = (
            round((successful_checks / total_checks) * 100, 2)
            if total_checks > 0
            else 100.0
        )

        latencies = [
            item.latency_ms for item in checks if item.latency_ms is not None
        ]
        average_latency_ms = (
            round(sum(latencies) / len(latencies), 2) if latencies else None
        )

        return EndpointMetricsResponse(
            endpoint_id=endpoint_id,
            total_checks=total_checks,
            successful_checks=successful_checks,
            failed_checks=failed_checks,
            uptime_percentage=uptime_percentage,
            average_latency_ms=average_latency_ms,
        )

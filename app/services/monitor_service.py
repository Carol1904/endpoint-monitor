from datetime import datetime, timezone
import logging
import time

from fastapi import HTTPException, status
import httpx
from sqlalchemy.orm import Session

from app.models.endpoint import CheckResult, Endpoint, Incident
from app.repositories.endpoint_repo import EndpointRepository
from app.schemas.endpoint import EndpointCreate, EndpointMetricsResponse, EndpointUpdate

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
        return self.repo.list_endpoints(is_active=is_active, skip=skip, limit=limit)

    def get_endpoint(self, endpoint_id: int) -> Endpoint | None:
        return self.repo.get_endpoint(endpoint_id)

    def get_endpoint_or_404(self, endpoint_id: int) -> Endpoint:
        endpoint = self.repo.get_endpoint(endpoint_id)
        if endpoint is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Endpoint não encontrado.",
            )
        return endpoint

    def update_endpoint(self, endpoint_id: int, payload: EndpointUpdate) -> Endpoint | None:
        endpoint = self.repo.get_endpoint(endpoint_id)
        if endpoint is None:
            return None
        return self.repo.update_endpoint(endpoint, payload)

    def delete_endpoint(self, endpoint_id: int) -> bool:
        endpoint = self.repo.get_endpoint(endpoint_id)
        if endpoint is None:
            return False
        self.repo.delete_endpoint(endpoint)
        return True

    def list_checks(
        self,
        endpoint_id: int,
        *,
        is_success: bool | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[CheckResult]:
        return self.repo.list_checks(
            endpoint_id,
            is_success=is_success,
            skip=skip,
            limit=limit,
        )

    def list_incidents(
        self,
        endpoint_id: int,
        *,
        status: str | None = None,
        status_filter: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Incident]:
        effective_status = status if status is not None else status_filter
        return self.repo.list_incidents(
            endpoint_id,
            status=effective_status,
            skip=skip,
            limit=limit,
        )

    def get_metrics(self, endpoint_id: int) -> EndpointMetricsResponse | None:
        endpoint = self.repo.get_endpoint(endpoint_id)
        if endpoint is None:
            return None

        checks = self.repo.list_checks(endpoint_id, skip=0, limit=10000)
        total_checks = len(checks)
        successful_checks = sum(1 for c in checks if c.is_success)
        failed_checks = total_checks - successful_checks

        uptime_percentage = (
            round((successful_checks / total_checks) * 100.0, 2)
            if total_checks > 0
            else 100.0
        )

        latencies = [c.latency_ms for c in checks if c.latency_ms is not None]
        avg_latency_ms = round(sum(latencies) / len(latencies), 2) if latencies else None

        open_incidents = len(
            self.repo.list_incidents(endpoint_id, status="open", skip=0, limit=1000)
        )

        return EndpointMetricsResponse(
            endpoint_id=endpoint_id,
            total_checks=total_checks,
            successful_checks=successful_checks,
            failed_checks=failed_checks,
            uptime_percentage=uptime_percentage,
            avg_latency_ms=avg_latency_ms,
            open_incidents=open_incidents,
        )

    def _send_webhook_alert(
        self,
        endpoint: Endpoint,
        event: str,
        incident: Incident,
        check: CheckResult,
    ) -> None:
        if not endpoint.webhook_url:
            logger.info(
                "Alerta [%s] para endpoint_id=%s (%s) — incidente_id=%s (sem webhook_url configurada).",
                event,
                endpoint.id,
                endpoint.name,
                incident.id,
            )
            return

        payload = {
            "event": event,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "endpoint": {
                "id": endpoint.id,
                "name": endpoint.name,
                "url": endpoint.url,
                "method": endpoint.method,
                "expected_status": endpoint.expected_status,
            },
            "incident": {
                "id": incident.id,
                "status": incident.status,
                "reason": incident.reason,
                "started_at": incident.started_at.isoformat() if incident.started_at else None,
                "resolved_at": incident.resolved_at.isoformat() if incident.resolved_at else None,
            },
            "check": {
                "id": check.id,
                "status_code": check.status_code,
                "latency_ms": check.latency_ms,
                "is_success": check.is_success,
                "error_message": check.error_message,
                "checked_at": check.checked_at.isoformat() if check.checked_at else None,
            },
        }

        try:
            with httpx.Client(timeout=5.0) as client:
                response = client.post(endpoint.webhook_url, json=payload)
            logger.info(
                "Alerta [%s] enviado para %s (endpoint_id=%s, incidente_id=%s) -> HTTP %s",
                event,
                endpoint.webhook_url,
                endpoint.id,
                incident.id,
                response.status_code,
            )
        except Exception as exc:
            logger.warning(
                "Falha ao enviar alerta [%s] para %s (endpoint_id=%s, incidente_id=%s): %s",
                event,
                endpoint.webhook_url,
                endpoint.id,
                incident.id,
                exc,
            )

    def run_check(self, endpoint_id: int) -> CheckResult | None:
        endpoint = self.repo.get_endpoint(endpoint_id)
        if endpoint is None:
            return None

        start_perf = time.perf_counter()
        status_code: int | None = None
        is_success = False
        error_message: str | None = None

        try:
            with httpx.Client(timeout=endpoint.timeout_seconds, follow_redirects=True) as client:
                response = client.request(endpoint.method, endpoint.url)
            status_code = response.status_code
            if status_code == endpoint.expected_status:
                is_success = True
            else:
                error_message = (
                    f"Status inesperado: esperado {endpoint.expected_status}, obtido {status_code}."
                )
        except httpx.TimeoutException:
            error_message = f"Timeout após {endpoint.timeout_seconds}s ao aceder a {endpoint.url}."
        except httpx.RequestError as exc:
            error_message = f"Erro de rede ao aceder a {endpoint.url}: {exc}"

        elapsed_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)

        check = self.repo.create_check(
            endpoint_id=endpoint.id,
            status_code=status_code,
            latency_ms=elapsed_ms,
            is_success=is_success,
            error_message=error_message,
        )

        open_incident = self.repo.get_open_incident(endpoint.id)

        if not is_success:
            if open_incident is None:
                incident = self.repo.create_incident(
                    endpoint_id=endpoint.id,
                    reason=error_message or "Falha na verificação do endpoint.",
                )
                self._send_webhook_alert(endpoint, "incident.opened", incident, check)
        else:
            if open_incident is not None:
                incident = self.repo.resolve_incident(open_incident)
                self._send_webhook_alert(endpoint, "incident.resolved", incident, check)

        return check

import logging
import threading
import time
from datetime import datetime, timezone

from app.db.session import SessionLocal
from app.models.endpoint import CheckResult, Endpoint
from app.services.monitor_service import MonitorService

logger = logging.getLogger(__name__)


class EndpointMonitorWorker:
    def __init__(self, poll_interval_seconds: float = 5.0) -> None:
        self.poll_interval_seconds = poll_interval_seconds
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def _is_due(self, endpoint: Endpoint, now: datetime, last_check: CheckResult | None) -> bool:
        if last_check is None:
            return True
        last_checked_at = last_check.checked_at
        if last_checked_at.tzinfo is None:
            last_checked_at = last_checked_at.replace(tzinfo=timezone.utc)
        elapsed = (now - last_checked_at).total_seconds()
        return elapsed >= endpoint.interval_seconds

    def run_once(self) -> None:
        now = datetime.now(timezone.utc)
        db = SessionLocal()
        try:
            service = MonitorService(db)
            active_endpoints = service.list_endpoints(is_active=True, skip=0, limit=1000)
            for endpoint in active_endpoints:
                checks = service.list_checks(endpoint.id, skip=0, limit=1)
                last_check = checks[0] if checks else None
                if self._is_due(endpoint, now, last_check):
                    try:
                        service.run_check(endpoint.id)
                    except Exception as exc:
                        logger.exception(
                            "Erro inesperado ao checar endpoint_id=%s no worker: %s",
                            endpoint.id,
                            exc,
                        )
        finally:
            db.close()

    def _loop(self) -> None:
        logger.info("Worker periódico de endpoints iniciado.")
        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception as exc:
                logger.exception("Falha no ciclo do worker de endpoints: %s", exc)
            self._stop_event.wait(self.poll_interval_seconds)
        logger.info("Worker periódico de endpoints encerrado.")

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop,
            name="endpoint-monitor-worker",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=5.0)

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _validate_optional_http_url(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
        raise ValueError("URL deve começar com http:// ou https://")
    return cleaned


class EndpointBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    url: str = Field(..., min_length=1, max_length=500)
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"] = "GET"
    expected_status: int = Field(default=200, ge=100, le=599)
    timeout_seconds: float = Field(default=5.0, gt=0, le=120)
    interval_seconds: int = Field(default=60, ge=5, le=86400)
    is_active: bool = True
    webhook_url: str | None = Field(default=None, max_length=500)

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        validated = _validate_optional_http_url(value)
        if not validated:
            raise ValueError("URL é obrigatória")
        return validated

    @field_validator("webhook_url")
    @classmethod
    def validate_webhook_url(cls, value: str | None) -> str | None:
        return _validate_optional_http_url(value)


class EndpointCreate(EndpointBase):
    pass


class EndpointUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    url: str | None = Field(default=None, min_length=1, max_length=500)
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"] | None = None
    expected_status: int | None = Field(default=None, ge=100, le=599)
    timeout_seconds: float | None = Field(default=None, gt=0, le=120)
    interval_seconds: int | None = Field(default=None, ge=5, le=86400)
    is_active: bool | None = None
    webhook_url: str | None = Field(default=None, max_length=500)

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        validated = _validate_optional_http_url(value)
        if not validated:
            raise ValueError("URL não pode ser vazia")
        return validated

    @field_validator("webhook_url")
    @classmethod
    def validate_webhook_url(cls, value: str | None) -> str | None:
        return _validate_optional_http_url(value)


class EndpointResponse(EndpointBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class CheckResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    endpoint_id: int
    status_code: int | None
    latency_ms: float | None
    is_success: bool
    error_message: str | None
    checked_at: datetime


class IncidentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    endpoint_id: int
    status: str
    reason: str | None
    started_at: datetime
    resolved_at: datetime | None


class EndpointMetricsResponse(BaseModel):
    endpoint_id: int
    total_checks: int
    successful_checks: int
    failed_checks: int
    uptime_percentage: float
    avg_latency_ms: float | None
    open_incidents: int

from typing import Any, Literal
from uuid import uuid4
from datetime import datetime, timezone
from pydantic import BaseModel, ConfigDict, Field

Backend = Literal["auto", "public_api", "web_session"]


def now():
    return datetime.now(timezone.utc).isoformat()


class Tenant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    tenant_name: str = Field(min_length=1, max_length=128)
    console_url: str
    api_origin: str | None = None
    remote_tenant_id: str | None = None
    auth_mode: str | None = None
    created_at: str = Field(default_factory=now)
    last_verified_at: str | None = None


class Result(BaseModel):
    status: str = "success"
    tenant_id: str | None = None
    tenant_name: str | None = None
    operation: str
    adapter: str | None = None
    auth_mode: str | None = None
    capability_status: str = "unknown"
    verified_at: str | None = None
    fallback_errors: list[dict] = Field(default_factory=list)
    language: str | None = None
    time_range: dict | None = None
    query_id: str | None = None
    total: dict = Field(default_factory=lambda: {"value": None, "relation": "unknown"})
    returned: int = 0
    is_partial: bool = False
    timed_out: bool = False
    truncated: bool = False
    datasets: list[str] = Field(default_factory=list)
    failed_sources: list[dict] = Field(default_factory=list)
    rows: list[dict] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    request_id: str = Field(default_factory=lambda: str(uuid4()))
    error: dict | None = None

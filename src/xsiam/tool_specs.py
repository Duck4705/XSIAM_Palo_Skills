"""Shared typed tool contracts for both MCP and CLI; no business logic."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field
from .models import Backend


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TenantInput(Strict):
    tenant_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$", description="Exact locally registered tenant ID")


class Investigation(TenantInput):
    backend: Backend = "auto"


class Register(TenantInput):
    console_url: str
    api_origin: str | None = None
    tenant_name: str | None = None


class Page(Investigation):
    limit: int = Field(100, ge=1, le=1000)
    offset: int = Field(0, ge=0, le=1000000)


class DatasetList(Page):
    dataset_names: list[Annotated[str,Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")]] | None = Field(None,min_length=1,max_length=20)
    check_access: bool = Field(False,description="Opt in to bounded read probes; unverified field schemas remain unknown")
    access_check_limit: int = Field(3,ge=1,le=5)
    access_timeout_seconds: int = Field(15,ge=1,le=60)


class ListRecords(Page):
    time_range: str = "24h"
    start: str | None = None
    end: str | None = None
    severity: str | None = None
    status: str | None = None
    hostname: str | None = None


class Issues(ListRecords):
    detection_method: str | None = None
    exclude_categories: list[str] = Field(default=[],max_length=20)
    exclude_detection_methods: list[str] = Field(default=[],max_length=20)
    exclude_statuses: list[str] = Field(default=[],max_length=20)


class Issue(Investigation):
    issue_id: Annotated[int,Field(ge=0)] | Annotated[str,Field(pattern=r"^[A-Za-z0-9_-]{1,200}$")]


class Case(Investigation):
    case_id: int = Field(ge=0)
    limit: int = Field(100, ge=1, le=1000)


class Endpoints(Page):
    hostname: str | None = None
    ip: str | None = None


class Endpoint(Investigation):
    endpoint_id: str = Field(min_length=1, max_length=200)


class Asset(Investigation):
    asset_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,200}$")


class Dataset(Investigation):
    dataset: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")


class Query(Investigation):
    query: str = Field(min_length=1, max_length=16384)
    start: str | None = None
    end: str | None = None
    time_range: str = "24h"


class Search(Query):
    limit: int = Field(100, ge=1, le=1000)
    timeout_seconds: int = Field(60, ge=1, le=120)


class QueryResults(Investigation):
    query_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,200}$")
    limit: int = Field(100, ge=1, le=1000)


IOCType = Literal["ipv4", "ipv6", "domain", "url", "md5", "sha1", "sha256"]


class IOC(Strict):
    type: IOCType
    value: str = Field(min_length=1, max_length=2048)


class Hunt(Investigation):
    iocs: list[IOC] = Field(min_length=1, max_length=20)
    time_range: str = "24h"
    limit: int = Field(100, ge=1, le=1000)


class Indicator(Investigation):
    ioc_type: IOCType
    value: str = Field(min_length=1, max_length=2048)
    limit: int = Field(100, ge=1, le=1000)


SPECS = {
    "list_tenants": (Strict, "List local tenant profiles; returns no credentials."),
    "register_tenant": (Register, "Register a local HTTPS tenant profile; does not contact XSIAM."),
    "login": (TenantInput, "Open native local API-key or manual Browser/MFA dialog; never pass secrets as parameters."),
    "status": (TenantInput, "Read local session expiry and per-operation verification; does not imply fresh server authentication."),
    "health": (Investigation, "Validate access with an authenticated read: XQL quota for Public API, reviewed session identity for Web session."),
    "logout": (TenantInput, "Delete this tenant's local encrypted sessions and query bindings; does not revoke remote keys."),
    "list_issues": (Issues, "Read bounded Issues page filtered by observation time, severity, status, detection method or asset name."),
    "get_issue_details": (Issue, "Read an exact Issue identity: numeric Public API ID or string Web internal ID."),
    "list_cases": (ListRecords, "Read bounded Cases page filtered by creation time, severity, status or asset name."),
    "get_case_details": (Case, "Read exact Case plus bounded artifacts and timeline; reports missing sections separately."),
    "list_datasets": (DatasetList, "List dataset metadata and session-scoped read_access evidence; optional bounded probes, unknown is not locked."),
    "get_dataset_schema": (Dataset, "Read locally imported tenant-verified field metadata; unsupported when unavailable."),
    "check_xql": (Query, "Check restricted local XQL grammar, field metadata and time policy; no server syntax validation."),
    "search_xql": (Search, "Submit a read XQL job and poll within a bounded budget; return pending ID without resubmission."),
    "get_query_results": (QueryResults, "Poll only a query ID previously bound to this tenant and adapter."),
    "hunt_ioc": (Hunt, "Hunt validated IOCs across locally verified dataset mappings; report source failures and coverage."),
    "get_indicator_details": (Indicator, "Read indicator metadata, distinct from observed activity; requires appropriate server permission."),
    "list_endpoints": (Endpoints, "Read paged endpoint inventory with optional exact hostname/IP filters."),
    "get_endpoint_details": (Endpoint, "Read endpoint inventory by its exact endpoint ID."),
    "list_assets": (Page, "Read bounded asset inventory page; arbitrary unverified field filters are not accepted."),
    "get_asset_details": (Asset, "Read asset details using a validated path identifier."),
}

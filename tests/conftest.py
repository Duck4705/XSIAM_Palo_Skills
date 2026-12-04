import json
import httpx
import pytest
from xsiam.store import Store
from xsiam.models import Tenant
from xsiam.client import XSIAMClient


class Vault:
    def __init__(self):
        self.values = {}
    def get_password(self, service, account):
        return self.values.get((service, account))
    def set_password(self, service, account, value):
        self.values[service, account] = value


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path, Vault())
    for tenant in ("alpha", "beta"):
        store.put_tenant(Tenant(tenant_id=tenant, tenant_name=tenant, console_url=f"https://{tenant}.example.com", api_origin=f"https://api-{tenant}.example.com"))
        store.save_secret(tenant, "public_api", {"key_id": "sample-id", "key": "synthetic-secret", "mode": "standard", "api_origin": f"https://api-{tenant}.example.com", "verified_at": "2026-11-29T00:00:00Z"})
        store.put("metadata", tenant, "sample_events", {"dataset": "sample_events", "fields": {"_time": "timestamp", "sample_ip": "string", "sample_domain": "string"}, "time_field": "_time", "source": "sanitized mock fixture, not a real tenant", "verified_at": "2026-11-29T00:00:00Z", "ioc_fields": {"ipv4": ["sample_ip"], "domain": ["sample_domain"]}})
    return store


@pytest.fixture
def api(store):
    calls = []
    def respond(request):
        calls.append(request)
        route = request.url.path
        if route.endswith("start_xql_query"):
            payload = {"reply": "query-123"}
        elif route.endswith("get_query_results"):
            payload = {"reply": {"status": "SUCCESS", "number_of_results": 1, "results": {"data": [{"_time": 1000, "sample_ip": "203.0.113.10"}]}}}
        elif route.endswith("get_quota"):
            payload = {"reply": {"used_quota": 0.1}}
        elif route.endswith("get_datasets"):
            payload = {"reply": [{"dataset_name": "sample_events", "type": "Raw"}]}
        elif route.endswith("issue/search"):
            payload = {"reply": {"DATA": [{"id": 7, "name": "Synthetic issue"}], "TOTAL_COUNT": 1, "FILTER_COUNT": 1}}
        elif route.endswith("case/search"):
            payload = {"reply": {"DATA": [{"case_id": 8, "case_name": "Synthetic case"}], "TOTAL_COUNT": 1, "FILTER_COUNT": 1}}
        elif "/artifacts/" in route:
            payload = [{"case_id": 8, "network_artifacts": {"DATA": [], "TOTAL_COUNT": 0}}]
        elif "/timeline/" in route:
            payload = {"reply": {"DATA": [{"record_id": "r1", "occurred_at": 1000, "record_name": "Observed event"}], "TOTAL_COUNT": 1, "FILTER_COUNT": 1}}
        elif route.endswith("get_endpoint"):
            payload = {"reply": {"endpoints": [{"endpoint_id": "e1", "endpoint_name": "host.example.com"}], "total_count": 1, "result_count": 1}}
        elif route.endswith("assets"):
            payload = {"reply": {"data": [{"xdm.asset.id": "a1"}], "metadata": {"total_count": 1}}}
        elif "/assets/" in route:
            payload = {"data": [{"xdm.asset.id": "a1"}]}
        elif route.endswith("indicators/get"):
            payload = {"objects": [{"indicator": "203.0.113.10", "type": "ip"}], "objects_count": 1}
        else:
            raise AssertionError("Unexpected API call")
        return httpx.Response(200, json=payload)
    return XSIAMClient(store, httpx.MockTransport(respond)), calls

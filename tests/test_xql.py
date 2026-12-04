import httpx
import pytest
from xsiam.errors import Error
from xsiam.xql import validate_query,timeframe
from xsiam.client import XSIAMClient


@pytest.mark.parametrize("query", ["dataset=sample_events | dataset create x", "dataset=sample_events;delete", "dataset=sample_events // comment", "dataset=sample_events | filter sample_ip = run()", "dataset=sample_events | join (dataset=other)", "dataset=sample_events | limit 1001", "dataset=sample_events || limit 1", "dataset=sample_events | filter sample_ip = \"x\" or", "dataset=sample_events | config timeframe=9999"])
def test_fail_closed_grammar(store,query):
    with pytest.raises(Error):
        validate_query(query,store,"alpha")


def test_quoted_pipe_not_stage(store):
    assert validate_query('dataset=sample_events | filter sample_domain = "a|b" | fields _time, sample_domain | limit 10',store,"alpha")=="sample_events"


@pytest.mark.parametrize("kwargs", [{"time_range":"32d"},{"time_range":"0h"},{"start":"2026-01-01"},{"start":"2026-01-01T00:00:00","end":"2026-01-02T00:00:00"},{"start":"2026-01-02T00:00:00Z","end":"2026-01-01T00:00:00Z"}])
def test_time_bounds(kwargs):
    with pytest.raises(Error):timeframe(**kwargs)


def test_submit_poll_tenant_binding(api):
    client,calls=api
    result=client.call("search_xql",tenant_id="alpha",query="dataset=sample_events | limit 1")
    assert result["status"]=="success",result
    assert result["query_id"]=="query-123" and result["returned"]==1
    submitted=calls[0].read()
    assert b'"tenants":[]' in submitted and b'"timeframe"' in submitted
    before=len(calls)
    error=client.call("get_query_results",tenant_id="beta",query_id="query-123")
    assert error["error"]["code"]=="tenant_mismatch" and len(calls)==before


def test_pending_budget_and_no_resubmit(store):
    calls=[]
    def respond(r):
        calls.append(r)
        return httpx.Response(200,json={"reply":"query-123"} if r.url.path.endswith("start_xql_query") else {"reply":{"status":"PENDING"}})
    client=XSIAMClient(store,httpx.MockTransport(respond))
    result=client.call("search_xql",tenant_id="alpha",query="dataset=sample_events",timeout_seconds=1)
    assert result["status"]=="query_pending",result
    second=client.call("search_xql",tenant_id="alpha",query="dataset=sample_events",timeout_seconds=1)
    assert second["error"]["code"]=="quota_exceeded"
    assert sum(r.url.path.endswith("start_xql_query") for r in calls)==1


def test_uncertain_submission_keeps_reservation(store):
    calls=[]
    def respond(r):
        calls.append(r)
        raise httpx.ReadTimeout("customer-secret")
    client=XSIAMClient(store,httpx.MockTransport(respond))
    one=client.call("search_xql",tenant_id="alpha",query="dataset=sample_events")
    two=client.call("search_xql",tenant_id="alpha",query="dataset=sample_events")
    assert one["error"]["code"]=="network_unreachable"
    assert two["error"]["code"]=="quota_exceeded" and len(calls)==1
    assert "customer-secret" not in str(one)


def test_policy_check_not_server_validation(api):
    client,calls=api
    result=client.call("check_xql",tenant_id="alpha",query="dataset=sample_events")
    assert result["data"]["server_syntax_verified"] is False
    assert not calls

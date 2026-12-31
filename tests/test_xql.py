import httpx
import pytest
from xsiam.errors import Error
from xsiam.xql import validate_query,timeframe
from xsiam.client import XSIAMClient


def test_slow_submit_returns_pending_id_without_tiny_timeout_poll(store, monkeypatch):
    from xsiam.xql import XQLEngine
    clock=[0]
    monkeypatch.setattr("xsiam.xql.time.monotonic", lambda: clock[0])
    class Adapter:
        name="public_api"
        def read(self, operation, *args, **kwargs):
            assert operation=="xql_start", "Do not poll after the budget was consumed"
            clock[0]=2
            return {"reply":"slow-query"}
    result=XQLEngine(store,"alpha",Adapter()).search("dataset=sample_events",timeout_seconds=1)
    assert result["status"]=="query_pending" and result["timed_out"]
    assert result["query_id"]=="slow-query"
    assert store.get("queries","alpha","__active__")=={"query_id":"slow-query"}
    assert store.get("queries","alpha","slow-query")["adapter"]=="public_api"


def test_submit_timeout_preserves_ambiguous_job_reservation(store):
    from xsiam.xql import XQLEngine
    class Adapter:
        name="web_session"
        def read(self, *args, **kwargs):
            raise Error("query_timeout", "Request completion unknown")
    with pytest.raises(Error) as error:
        XQLEngine(store,"alpha",Adapter()).search("dataset=sample_events")
    assert error.value.code=="query_timeout"
    assert store.get("queries","alpha","__active__")["state"]=="submitting"


@pytest.mark.parametrize("copies", [0,1,2])
def test_reconciliation_requires_one_exact_job_and_preserves_reservation(store,copies):
    from xsiam.xql import XQLEngine
    from xsiam.web_xql import normalize,request_for
    stamp=1797049781000
    query="dataset=sample_events | limit 10"
    active={"state":"submitting","created_at":stamp/1000}
    store.put("queries","alpha","__active__",active)
    class Adapter:
        name="web_session"
        def read(self,operation,body,**kwargs):
            assert operation=="xql_history"
            _,payload=request_for(operation,body,store,"alpha")
            assert payload["filter_data"]["filter"]["OR"][0]["SEARCH_VALUE"]==query+" | limit 10"
            row={"EXECUTION_ID":"recovered-id","EXECUTION_TIMESTAMP":stamp,"STATUS":"STATUS_040_OK",
                 "QUERY_SYNTAX":query+" | limit 10","TIMEFRAME_DURATION_SECS":3600}
            return normalize(operation,{"reply":{"DATA":[row]*copies}},body)
    result=XQLEngine(store,"alpha",Adapter()).reconcile_submission(query,limit=10)
    assert result["reservation_preserved"]
    if copies==1:
        assert result["query_id"]=="recovered-id"
        assert store.get("queries","alpha","__active__")=={"query_id":"recovered-id"}
    else:
        assert result["status"]=="unresolved"
        assert store.get("queries","alpha","__active__")==active


def test_history_ignored_filter_is_rejected():
    from xsiam.web_xql import normalize
    body={"request_data":{"query":"dataset=sample_events"}}
    row={"EXECUTION_ID":"other","EXECUTION_TIMESTAMP":1797049781000,"STATUS":"STATUS_040_OK","QUERY_SYNTAX":"dataset=other"}
    with pytest.raises(Error) as error:
        normalize("xql_history",{"reply":{"DATA":[row]}},body)
    assert error.value.code=="tenant_mismatch"


@pytest.mark.parametrize("query_id", [None,42,""])
def test_history_requires_valid_string_execution_id(query_id):
    from xsiam.web_xql import normalize
    body={"request_data":{"query":"dataset=sample_events"}}
    row={"EXECUTION_ID":query_id,"EXECUTION_TIMESTAMP":1797049781000,"STATUS":"STATUS_040_OK","QUERY_SYNTAX":"dataset=sample_events"}
    with pytest.raises(Error):normalize("xql_history",{"reply":{"DATA":[row]}},body)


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

import json
import httpx
from xsiam.security import redact
from xsiam.client import XSIAMClient


def test_redaction_nested():
    result=redact({"cookie":"x","nested":[{"Authorization":"key"}],"command":"password=secret bearer abcdef", "text":"known-value"},["known-value"])
    assert "secret" not in str(result) and "known-value" not in str(result)
    assert result["cookie"]=="[REDACTED]"


def test_no_fallback_permission_denied(store):
    calls=[]
    def respond(r):
        calls.append(r)
        return httpx.Response(403,json={"err_msg":"sensitive customer error"})
    result=XSIAMClient(store,httpx.MockTransport(respond)).call("list_issues",tenant_id="alpha",backend="auto")
    assert result["error"]["code"]=="permission_denied" and len(calls)==1
    assert "sensitive customer error" not in json.dumps(result)
    assert result["fallback_errors"]==[]


def test_audit_no_raw_query_or_secret(api):
    client,_=api
    client.call("search_xql",tenant_id="alpha",query='dataset=sample_events | filter sample_ip = "203.0.113.10"')
    text=(client.store.root/"audit.jsonl").read_text()
    assert "synthetic-secret" not in text
    assert "203.0.113.10" not in text and "sample_events" not in text
    assert all("duration" in json.loads(line) for line in text.splitlines())

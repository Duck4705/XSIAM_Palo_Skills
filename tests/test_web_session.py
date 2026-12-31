import contextlib
import json
import httpx
import pytest
from xsiam.browser import VerifiedLogin,manual_login
from xsiam.client import XSIAMClient
from xsiam.web_login import CONTRACT_KEY,reviewed_identity_contract
from xsiam.store import Store


def setup_session(store):
    url=store.tenant("alpha")["console_url"]
    store.put("metadata","alpha",CONTRACT_KEY,reviewed_identity_contract(url,"2026-11-29"))
    state={"cookies":[{"name":"session","value":"synthetic-browser-session","domain":"alpha.example.com","path":"/","secure":True},
                       {"name":"sso","value":"must-not-forward","domain":"sso.example.com","path":"/","secure":True}],"origins":[]}
    store.save_secret("alpha","web_session",{"console_origin":url,"mode":"browser","verified_at":"2026-11-29","storage_state":state})
    return state


@pytest.mark.parametrize("exception,expected", [
    (httpx.ConnectTimeout, "query_timeout"),
    (httpx.ReadTimeout, "query_timeout"),
    (httpx.WriteTimeout, "query_timeout"),
    (httpx.PoolTimeout, "query_timeout"),
    (httpx.ConnectError, "network_unreachable"),
])
def test_web_timeout_is_distinct_from_connection_failure(store, exception, expected):
    setup_session(store)
    calls=[]
    def respond(request):
        calls.append(request)
        raise exception("sensitive transport details", request=request)
    result=XSIAMClient(store,httpx.MockTransport(respond)).call("health",tenant_id="alpha",backend="web_session")
    assert result["error"]["code"]==expected
    assert result["timed_out"] is (expected=="query_timeout")
    assert len(calls)==1 and "sensitive transport details" not in str(result)
    assert json.loads((store.root/"audit.jsonl").read_text().splitlines()[-1])["error_code"]==expected


def test_schema_catalog_uses_reviewed_metadata_read_without_query_job(store):
    from xsiam.web_session import WebReadClient
    from xsiam.errors import Error
    setup_session(store)
    calls=[]
    def respond(request):
        calls.append(request)
        assert request.url.path=="/api/webapp/xql/get_intellisense_values/2"
        data=json.loads(request.content)
        assert data=={"isBioc":False,"isIngestion":False,"isStreamPipelineFilter":False,"tenants":None,
                      "isRealTimeCorrelation":False,"modelingRules":False,"isDatasetSbac":False}
        return httpx.Response(200,json={"reply":{"dataset":{"example":{}},"columns":{}}})
    output=WebReadClient(store,"alpha",httpx.MockTransport(respond)).read("schema_catalog")
    assert output["reply"]["dataset"]=={"example":{}} and len(calls)==1
    with pytest.raises(Error) as error:
        WebReadClient(store,"alpha",httpx.MockTransport(respond)).read("schema_catalog",{"unreviewed":True})
    assert error.value.code=="invalid_input"
    assert len(calls)==1


def test_web_session_encrypted_and_reused_by_another_store_instance(store):
    setup_session(store)
    assert b"synthetic-browser-session" not in (store.root/"state.sqlite3").read_bytes()
    second=Store(store.root,store.vault)
    calls=[]
    def respond(r):
        calls.append(r)
        assert r.url.host=="alpha.example.com" and r.url.path=="/api/jwt/"
        assert "synthetic-browser-session" in r.headers["cookie"]
        assert "must-not-forward" not in r.headers["cookie"]
        return httpx.Response(200,json={"email":"analyst@example.com","cortexTenantId":"","login_time":0,"expiry":0,"user_type":"user"})
    client=XSIAMClient(second,httpx.MockTransport(respond))
    output=client.call("health",tenant_id="alpha",backend="web_session")
    assert output["status"]=="success" and output["data"]["authenticated"],output
    assert output["adapter"]=="web_session" and len(calls)==1
    assert "synthetic-browser-session" not in str(output) and "analyst@example.com" not in str(output)


@pytest.mark.parametrize("http_status,code",[(401,"session_expired"),(403,"permission_denied"),(302,"session_expired"),(429,"rate_limited")])
def test_web_rejections_never_follow_redirects_or_change_tenant(store,http_status,code):
    setup_session(store)
    calls=[]
    def respond(r):
        calls.append(r)
        return httpx.Response(http_status,headers={"location":"https://other.example.com"})
    output=XSIAMClient(store,httpx.MockTransport(respond)).call("health",tenant_id="alpha",backend="web_session")
    assert output["error"]["code"]==code and len(calls)==1


def test_status_reports_web_session_and_auto_health_when_no_api_credential(store):
    setup_session(store)
    with store.db() as db:
        db.execute("DELETE FROM secrets WHERE tenant='alpha' AND adapter='public_api'")
    def respond(r):
        if r.url.path!="/api/jwt/":
            return httpx.Response(200,json={"reply":{"DATA":[{"internal_id":"synthetic-issue"}]}})
        return httpx.Response(200,json={"email":"analyst@example.com","cortexTenantId":"mock","login_time":1,"expiry":2,"user_type":"user"})
    client=XSIAMClient(store,httpx.MockTransport(respond))
    assert client.call("status",tenant_id="alpha")["data"]["authenticated"] is True
    assert client.call("health",tenant_id="alpha")["adapter"]=="web_session"
    assert client.call("list_issues",tenant_id="alpha")["status"]=="success"


def test_browser_saves_encrypted_state_before_closing(store):
    from test_browser import Fake
    class Browser(Fake):
        def goto(self,url,**kwargs):pass
        def storage_state(self):
            assert not self.closed
            return {"cookies":[],"origins":[]}
    browser=Browser()
    proof=VerifiedLogin("alpha","https://alpha.example.com",True,True,True)
    output=manual_login("https://alpha.example.com",tenant_id="alpha",store=store,persist_session=True,
                        verifier=lambda c:proof,factory=lambda:contextlib.nullcontext(browser))
    assert browser.closed and output["data"]["session_persisted"] is True
    assert store.secret("alpha","web_session")["storage_state"]=={"cookies":[],"origins":[]}
    assert "storage_state" not in json.dumps(output)

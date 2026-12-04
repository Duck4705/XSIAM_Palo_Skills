import json
from types import SimpleNamespace
import pytest
from xsiam.browser import manual_login
from xsiam.errors import Error
from xsiam.web_login import CONTRACT_KEY, ReviewedSessionVerifier, reviewed_identity_contract, tenant_verifier


def response(*, url="https://console.example.com/api/jwt/", method="GET", status=200,
             content_type="application/json", data=None):
    if data is None:
        data={"email":"analyst@example.com","cortexTenantId":"synthetic-tenant","login_time":1000,"expiry":2000,"user_type":"user"}
    return SimpleNamespace(url=url,request=SimpleNamespace(method=method),status=status,
                           headers={"content-type":content_type},body=lambda:json.dumps(data).encode())


def verifier():
    return ReviewedSessionVerifier("sample","https://console.example.com",reviewed_identity_contract("https://console.example.com","2026-11-29"))


def test_reviewed_identity_response_confirms_without_exposing_claims():
    check=verifier()
    check.observe(response())
    evidence=check(None)
    assert evidence.tenant_id=="sample" and evidence.authenticated_read
    assert "analyst@example.com" not in str(evidence)


@pytest.mark.parametrize("kwargs",[
    {"url":"https://sso.example.com/api/jwt/"},
    {"url":"https://console.example.com/api/jwt/?forward=other"},
    {"url":"https://console.example.com/dashboard"},
    {"method":"POST"}, {"status":401}, {"status":302}, {"content_type":"text/html"},
])
def test_login_pages_redirects_wrong_origin_and_method_do_not_confirm(kwargs):
    check=verifier();check.observe(response(**kwargs))
    assert check(None) is None


@pytest.mark.parametrize("data",[{}, {"email":"analyst@example.com"},
    {"email":"","cortexTenantId":"synthetic-tenant","login_time":1,"expiry":1,"user_type":"user"}])
def test_invalid_identity_schema_is_not_success(data):
    check=verifier();check.observe(response(data=data))
    with pytest.raises(Error) as error:check(None)
    assert error.value.code=="api_schema_changed"


def test_contract_is_tenant_scoped_and_requires_explicit_local_review(store):
    assert tenant_verifier(store,"alpha") is None
    contract=reviewed_identity_contract("https://api-alpha.example.com","2026-11-29")
    store.put("metadata","alpha",CONTRACT_KEY,contract)
    with pytest.raises(Error) as error:tenant_verifier(store,"alpha")
    assert error.value.code=="tenant_mismatch"
    assert tenant_verifier(store,"beta") is None


def test_review_contract_cannot_turn_a_write_route_into_login_verification():
    contract=reviewed_identity_contract("https://console.example.com","2026-11-29")
    contract.update(path="/api/arbitrary",method="POST")
    with pytest.raises(Error):ReviewedSessionVerifier("sample","https://console.example.com",contract)


def test_observed_schema_does_not_invent_positive_timestamps_or_nonempty_optional_claims():
    check=verifier()
    check.observe(response(data={"email":"analyst@example.com","cortexTenantId":"","login_time":0,"expiry":0,"user_type":""}))
    assert check(None).authenticated_read is True


def test_real_default_login_path_loads_reviewed_verifier_and_closes(store,monkeypatch):
    import contextlib
    from test_browser import Fake
    console=store.tenant("alpha")["console_url"]
    store.put("metadata","alpha",CONTRACT_KEY,reviewed_identity_contract(console,"2026-11-29"))
    monkeypatch.setattr("xsiam.store.Store",lambda:store)
    class Browser(Fake):
        def on(self,event,handler):
            assert event=="response"
            self.handler=handler
        def goto(self,url,**kwargs):
            assert url==console
            self.handler(response(url=console+"/api/jwt/"))
    browser=Browser()
    result=manual_login(console,tenant_id="alpha",factory=lambda:contextlib.nullcontext(browser))
    assert result["status"]=="success" and browser.closed

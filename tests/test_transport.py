import httpx
import pytest
from xsiam.errors import Error
from xsiam.transport import Transport
from xsiam.security import origin


@pytest.mark.parametrize("url", ["http://example.com", "https://user:pass@example.com", "https://example.com/%252e%252e", "https://example.com?next=evil", "https://example.com#x", "https://example.com/../evil", "https://example.com\\@evil.com", "https://example.com\r\nX:1"])
def test_bad_origins(url):
    with pytest.raises(Error):
        origin(url)


@pytest.mark.parametrize("op", ["/public_api/v1/endpoints/isolate", "https://evil.example", "../xql/start", "delete", "__dict__"])
def test_allowlist_rejects_without_network(store, op):
    transport = Transport(store, "alpha", http_transport=httpx.MockTransport(lambda r: pytest.fail("Unexpected network")))
    with pytest.raises(Error):
        transport.request(op)


@pytest.mark.parametrize("status,code", [(401,"invalid_credentials"), (402,"license_restricted"), (403,"permission_denied"), (302,"session_expired"), (404,"unsupported_capability")])
def test_errors_no_retry_or_redirect(store, status, code):
    calls=[]
    def respond(request):
        calls.append(request)
        return httpx.Response(status, headers={"location":"https://evil.example"})
    with pytest.raises(Error) as error:
        Transport(store,"alpha",http_transport=httpx.MockTransport(respond)).request("quota")
    assert error.value.code == code
    assert len(calls)==1
    assert calls[0].url.host=="api-alpha.example.com"


def test_schema_and_payload_denied(store):
    transport=Transport(store,"alpha",http_transport=httpx.MockTransport(lambda r: pytest.fail("Unexpected network")))
    for body in ({"arbitrary": "value"}, {"request_data":{"query":"dataset=sample_events | dataset create x", "timeframe":{"from":1,"to":2}}}):
        with pytest.raises(Error):
            transport.request("xql_start",body)


@pytest.mark.parametrize("payload", [{}, {"reply": {}}, {"reply": {"used_quota": "wrong"}}])
def test_invalid_response(store,payload):
    with pytest.raises(Error) as error:
        Transport(store,"alpha",http_transport=httpx.MockTransport(lambda r:httpx.Response(200,json=payload))).request("quota")
    assert error.value.code=="api_schema_changed"


def test_response_size_bound(store):
    with pytest.raises(Error) as error:
        Transport(store,"alpha",http_transport=httpx.MockTransport(lambda r:httpx.Response(200,content=b"x"*524289,headers={"content-type":"application/json"}))).request("quota")
    assert error.value.code=="response_too_large"


def test_rate_limit_bounded(store,monkeypatch):
    monkeypatch.setattr("xsiam.transport.time.sleep",lambda _:None)
    calls=[]
    def respond(r):
        calls.append(r)
        return httpx.Response(429)
    with pytest.raises(Error) as error:
        Transport(store,"alpha",http_transport=httpx.MockTransport(respond)).request("quota")
    assert error.value.code=="rate_limited" and len(calls)==3


def test_html_not_authenticated(store):
    with pytest.raises(Error) as error:
        Transport(store,"alpha",http_transport=httpx.MockTransport(lambda r:httpx.Response(200,text="<html>Login</html>"))).request("quota")
    assert error.value.code=="session_expired"


def test_reviewed_legacy_endpoint_inventory_read(store):
    payload={"reply":[{"agent_id":"sample-agent","host_name":"host.example.com"}]}
    result=Transport(store,"alpha",http_transport=httpx.MockTransport(lambda r:httpx.Response(200,json=payload))).request("endpoints")
    assert result==payload

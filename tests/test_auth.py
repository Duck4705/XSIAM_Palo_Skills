import hashlib
import httpx
import pytest
from xsiam.auth import headers
from xsiam.errors import Error
from xsiam.login_ui import validate_api_login


def test_standard_and_advanced():
    assert headers("id", "key", "standard") == {"Authorization": "key", "x-xdr-auth-id": "id"}
    actual = headers("id", "key", "advanced", timestamp=123000, nonce="A"*64)
    assert actual["Authorization"] == hashlib.sha256(("key" + "A"*64 + "123000").encode()).hexdigest()
    assert headers("id", "key", "advanced")["x-xdr-nonce"] != headers("id", "key", "advanced")["x-xdr-nonce"]


@pytest.mark.parametrize("mode,key", [("hmac", "key"), ("standard", "bad\r\nheader")])
def test_invalid_auth(mode, key):
    with pytest.raises(Error):
        headers("id", key, mode)


def test_login_validates_schema_before_replace(store):
    old = store.secret("alpha", "public_api")
    with pytest.raises(Error):
        validate_api_login(store, "alpha", "new-id", "new-key", "https://api-alpha.example.com", "advanced", httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    assert store.secret("alpha", "public_api") == old
    output = validate_api_login(store, "alpha", "new-id", "new-key", "https://api-alpha.example.com", "advanced", httpx.MockTransport(lambda r: httpx.Response(200, json={"reply": {"used_quota": 0.1}})))
    assert output["status"] == "success"
    assert store.secret("alpha", "public_api")["mode"] == "advanced"
    assert "new-key" not in str(output)


def test_no_destination_switch(store):
    with pytest.raises(Error, match="differs"):
        validate_api_login(store, "alpha", "id", "key", "https://api-beta.example.com", "standard")

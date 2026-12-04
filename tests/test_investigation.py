import json
import pytest


@pytest.mark.parametrize("op,args", [("list_issues",{}),("get_issue_details",{"issue_id":7}),("list_cases",{}),("get_case_details",{"case_id":8}),("list_endpoints",{}),("get_endpoint_details",{"endpoint_id":"e1"}),("list_assets",{}),("get_asset_details",{"asset_id":"a1"}),("list_datasets",{}),("get_indicator_details",{"ioc_type":"ipv4","value":"203.0.113.10"})])
def test_read_groups(api,op,args):
    client,calls=api
    result=client.call(op,tenant_id="alpha",**args)
    assert result["status"]=="success",result
    assert result["returned"]==1
    assert result["adapter"]=="public_api"
    assert all(r.url.host=="api-alpha.example.com" for r in calls)
    assert "synthetic-secret" not in json.dumps(result)
    if op=="get_case_details":
        assert "case_timeline" in result["data"]
        assert "case_artifacts" in result["data"]


def test_capability_only_after_read(api):
    client,_=api
    before=client.call("status",tenant_id="alpha")
    assert before["data"]["capabilities"]["issues"]["status"]=="documented_not_tenant_verified"
    client.call("list_issues",tenant_id="alpha")
    after=client.call("status",tenant_id="alpha")
    assert after["data"]["capabilities"]["issues"]["status"]=="verified"
    assert client.call("status",tenant_id="beta")["data"]["capabilities"]["issues"]["status"]!="verified"


def test_web_never_falls_back(api):
    client,calls=api
    result=client.call("list_issues",tenant_id="alpha",backend="web_session")
    assert result["error"]["code"]=="unsupported_capability"
    assert not calls


def test_missing_tenant_and_schema(api):
    client,calls=api
    assert client.call("list_issues",tenant_id="alph")["error"]["code"]=="tenant_not_found"
    assert client.call("get_dataset_schema",tenant_id="alpha",dataset="unknown")["error"]["code"]=="unsupported_capability"
    assert not calls

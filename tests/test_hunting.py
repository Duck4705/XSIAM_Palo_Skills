import pytest
from xsiam.hunting import normalize_ioc
from xsiam.errors import Error


@pytest.mark.parametrize("kind,value,expected",[("ipv4","203.0.113.10","203.0.113.10"),("ipv6","2001:0db8::1","2001:db8::1"),("domain","Example.COM.","example.com"),("url","https://EXAMPLE.com/path#fragment","https://example.com/path"),("md5","A"*32,"a"*32),("sha1","B"*40,"b"*40),("sha256","C"*64,"c"*64)])
def test_normalization(kind,value,expected):assert normalize_ioc(kind,value)==expected


@pytest.mark.parametrize("kind,value",[("ipv4","999.1.1.1"),("ipv6","203.0.113.1"),("domain",'x" | dataset create y'),("url","https://user:password@example.com"),("md5","abc")])
def test_invalid(kind,value):
    with pytest.raises(Error):normalize_ioc(kind,value)


def test_hunt_dedup_and_provenance(api):
    client,calls=api
    result=client.call("hunt_ioc",tenant_id="alpha",iocs=[{"type":"ipv4","value":"203.0.113.10"}]*2)
    assert result["status"]=="success",result
    assert len(result["data"]["iocs"])==1
    assert result["rows"][0]["source"]=="sample_events"
    assert result["data"]["assessment"]=="Indeterminate"

import contextlib
import threading
import pytest
from xsiam.browser import VerifiedLogin, manual_login
from xsiam.errors import Error


class Fake:
    chromium=None
    closed=False
    def __init__(self):self.chromium=self
    def launch(self,**kwargs):
        assert kwargs=={"headless":False}
        return self
    def new_context(self,**kwargs):
        assert kwargs["ignore_https_errors"] is False
        return self
    def new_page(self):return self
    def goto(self,url,**kwargs):assert url=="https://console.example.com"
    def is_closed(self):return self.closed
    def is_connected(self):return not self.closed
    def wait_for_timeout(self,millis):pass
    def close(self):self.closed=True


def test_browser_cancellation():
    browser=Fake()
    cancel=threading.Event();cancel.set()
    with pytest.raises(Error) as error:
        manual_login("https://console.example.com",cancelled=cancel,factory=lambda:contextlib.nullcontext(browser))
    assert error.value.code=="login_cancelled" and browser.closed


def test_browser_closed_before_mfa():
    browser=Fake();browser.closed=True
    with pytest.raises(Error) as error:
        manual_login("https://console.example.com",factory=lambda:contextlib.nullcontext(browser))
    assert error.value.code=="login_cancelled"


def test_mfa_wait_timeout_no_false_success(monkeypatch):
    browser=Fake()
    times=iter([0,0,121])
    monkeypatch.setattr("xsiam.browser.time.monotonic",lambda:next(times))
    with pytest.raises(Error) as error:
        manual_login("https://console.example.com",factory=lambda:contextlib.nullcontext(browser))
    assert error.value.code=="login_timeout" and browser.closed


def test_success_closes_browser_before_return_and_stops_polling():
    browser=Fake()
    evidence=VerifiedLogin("sample","https://console.example.com",True,True,True)
    calls=[]
    def verify(context):
        assert context is browser
        assert not browser.closed
        calls.append(context)
        return evidence if len(calls)==2 else None
    result=manual_login("https://console.example.com",tenant_id="sample",verifier=verify,
                        factory=lambda:contextlib.nullcontext(browser))
    assert browser.closed
    assert len(calls)==2
    assert result["status"]=="success"
    assert result["adapter"]=="web_session"
    assert result["data"]["session_persisted"] is False


@pytest.mark.parametrize("evidence,code",[
    (VerifiedLogin("other","https://console.example.com",True,True,True),"tenant_mismatch"),
    (VerifiedLogin("sample","https://other.example.com",True,True,True),"tenant_mismatch"),
    (VerifiedLogin("sample","https://console.example.com",True,True,False),"tenant_mismatch"),
    (VerifiedLogin("sample","https://console.example.com",False,True,True),"api_schema_changed"),
    (VerifiedLogin("sample","https://console.example.com",True,False,True),"api_schema_changed"),
    ({"status":"success"},"api_schema_changed"),
])
def test_unverified_success_is_rejected_and_browser_cleaned_up(evidence,code):
    browser=Fake()
    with pytest.raises(Error) as error:
        manual_login("https://console.example.com",tenant_id="sample",verifier=lambda context:evidence,
                     factory=lambda:contextlib.nullcontext(browser))
    assert error.value.code==code
    assert browser.closed


def test_cancel_during_verification_cannot_report_success():
    browser=Fake()
    cancel=threading.Event()
    def verify(context):
        cancel.set()
        return VerifiedLogin("sample","https://console.example.com",True,True,True)
    with pytest.raises(Error) as error:
        manual_login("https://console.example.com",tenant_id="sample",verifier=verify,cancelled=cancel,
                     factory=lambda:contextlib.nullcontext(browser))
    assert error.value.code=="login_cancelled" and browser.closed

"""Reviewed same-origin Web reads using encrypted dedicated-browser sessions."""
import json
import time
from uuid import uuid4
from urllib.parse import urlsplit, unquote
import httpx
from .errors import Error
from .models import now
from .security import origin
from .web_login import tenant_verifier, SESSION_READ_HEADERS

WEB_ROUTES={"health":("GET","/api/jwt/"),"datasets":("POST","/api/webapp/xql/get_available_datasets"),
            "schema_catalog":("POST","/api/webapp/xql/get_intellisense_values/2")}
WEB_ROUTES.update({op:("POST","/api/webapp/get_data") for op in ("issues","cases","endpoint","assets","asset")})
WEB_ROUTES.update({"xql_start":("POST","/api/webapp/xql/start_investigation"),
                   "xql_history":("POST","/api/webapp/get_query_history_no_counters/"),
                   "xql_status":("POST","/api/webapp/get_single_execution_data"),
                   "xql_rows":("POST","/api/webapp/get_view_def")})
WEB_ROUTES["indicators"]=("POST","/api/xti/v1/get_data")
READ_HEADERS=SESSION_READ_HEADERS

class WebReadClient:
    def __init__(self,store,tenant_id,http_transport=None):
        self.store,self.tenant_id=store,tenant_id
        self.console_origin=origin(store.tenant(tenant_id)["console_url"],allow_path=True)
        self.hostname=urlsplit(self.console_origin).hostname
        self.http_transport=http_transport

    def domain_matches(self,domain):
        return bool(domain) and (self.hostname==domain.lstrip(".") or (domain.startswith(".") and self.hostname.endswith(domain)))

    def read(self,operation,body=None,**kwargs):
        from filelock import FileLock,Timeout
        try:
            with FileLock(str(self.store.root/(self.tenant_id+'-web-read.lock')),timeout=10):
                if operation=="xql_results":
                    status=self._read("xql_status",body,**kwargs)
                    if status["reply"]["status"]!="SUCCESS":return status
                    try:rows=self._read("xql_rows",body,**kwargs)
                    except Error as exc:
                        exc.query_completed=True
                        raise
                    rows["reply"]["number_of_results"]=status["reply"]["number_of_results"]
                    self.store.put("capabilities",self.tenant_id,"web_xql_results",{"adapter":"web_session","status":"verified","verified_at":now()})
                    return rows
                return self._read(operation,body,**kwargs)
        except Timeout:
            raise Error("quota_exceeded","Another process is refreshing this tenant Web session") from None

    def _read(self,operation,body=None,**kwargs):
        if operation not in WEB_ROUTES:
            raise Error("unsupported_capability","Web operation is not in the reviewed read allowlist")
        query,payload=None,None
        if operation in {"issues","cases","endpoint","assets","asset","indicators"}:
            from .web_tables import request_for
            query,payload=request_for(operation,body,kwargs.get("path_id"))
        elif operation.startswith("xql_"):
            from .web_xql import request_for
            query,payload=request_for(operation,body,self.store,self.tenant_id)
        elif operation=="schema_catalog":
            if body not in (None,{}, {"request_data":{}}):
                raise Error("invalid_input","Schema catalog read takes no caller payload")
            payload={"isBioc":False,"isIngestion":False,"isStreamPipelineFilter":False,"tenants":None,
                     "isRealTimeCorrelation":False,"modelingRules":False,"isDatasetSbac":False}
        elif body not in (None,{}, {"request_data":{}}):
            raise Error("invalid_input","This reviewed Web read takes no payload")
        verifier=tenant_verifier(self.store,self.tenant_id)
        if verifier is None:raise Error("unsupported_capability","No reviewed Web session verifier for this tenant")
        session=self.store.secret(self.tenant_id,"web_session")
        if session.get("console_origin")!=self.console_origin:
            raise Error("tenant_mismatch","Encrypted Web session belongs to a different origin")
        jar=httpx.Cookies()
        for cookie in session.get("storage_state",{}).get("cookies",[]):
            if self.domain_matches(cookie.get("domain","")):
                jar.set(cookie["name"],cookie["value"],domain=cookie["domain"],path=cookie.get("path","/"))
        headers={k:v for k,v in session.get("read_headers",{}).items() if k.lower() in READ_HEADERS}
        # The console creates a new trace/request ID for every HTTP request.
        # Replaying the browser's captured ID yields HTTP 408 / err_code 459.
        headers["x-xdr-request-token"]=uuid4().hex
        for cookie in session.get("storage_state",{}).get("cookies",[]):
            if self.domain_matches(cookie.get("domain","")):
                header={"csrf_token":"x-csrf-token","XSRF-TOKEN":"x-xsrf-token"}.get(cookie["name"])
                if header:headers[header]=unquote(cookie["value"])
        headers.update({"Origin":self.console_origin,"Referer":self.console_origin+"/"})
        started=time.monotonic();status,error_code="error",None
        try:
            with httpx.Client(cookies=jar,headers=headers,verify=True,follow_redirects=False,trust_env=False,
                              transport=self.http_transport,timeout=min(kwargs.get("timeout",20),30)) as client:
                method,path=WEB_ROUTES[operation]
                request_args={"params":query}
                if payload is not None:request_args["json"]=payload
                with client.stream(method,self.console_origin+path,**request_args) as response:
                    if response.status_code==401 or 300<=response.status_code<400:
                        raise Error("session_expired","Web session expired; login is required")
                    codes={402:"license_restricted",403:"permission_denied",429:"rate_limited"}
                    if response.status_code in codes:raise Error(codes[response.status_code],"Reviewed Web read was rejected")
                    if response.status_code in {408,504}:raise Error("query_timeout","Web read timed out or rejected a duplicate request")
                    if response.status_code!=200:raise Error("api_error","Web read was rejected")
                    if "application/json" not in response.headers.get("content-type","").lower():
                        raise Error("session_expired","Expected authenticated JSON, received a login page")
                    payload=bytearray()
                    for chunk in response.iter_bytes():
                        payload.extend(chunk)
                        if len(payload)>512*1024:raise Error("response_too_large","Web response exceeds 512 KiB")
                    if operation=="health":
                        from types import SimpleNamespace
                        verifier.observe(SimpleNamespace(url=str(response.url),request=SimpleNamespace(method="GET"),
                            status=200,headers=response.headers,body=lambda:bytes(payload)))
                        if verifier(None) is None:raise Error("session_validation_failed","Authenticated read could not be verified")
                        output={"authenticated":True,"session_read_verified":True,"verified_at":now()}
                    elif operation=="schema_catalog":
                        catalog=json.loads(payload)["reply"]
                        if (not isinstance(catalog,dict) or not isinstance(catalog.get("dataset"),dict)
                                or not isinstance(catalog.get("columns"),dict)):
                            raise Error("api_schema_changed","Invalid reviewed intellisense catalog")
                        output={"reply":catalog}
                    elif operation=="datasets":
                        items=json.loads(payload)["reply"]["DATA"]
                        if not isinstance(items,list) or any(not isinstance(item,dict) for item in items):
                            raise Error("api_schema_changed","Expected reviewed dataset metadata objects")
                        rows=[]
                        for item in items:
                            for name,value in item.items():
                                if not isinstance(value,str):raise Error("api_schema_changed","Dataset metadata schema changed")
                                rows.append({"dataset_name":name,"metadata_value":value})
                        output={"reply":rows}
                    elif operation.startswith("xql_"):
                        from .web_xql import normalize
                        output=normalize(operation,json.loads(payload),body)
                    else:
                        from .web_tables import normalize
                        output=normalize(operation,json.loads(payload),body)
                self.refresh_cookies(session,client.cookies)
            stamp=now()
            self.store.put("capabilities",self.tenant_id,"web_"+operation,{"adapter":"web_session","status":"verified","verified_at":stamp})
            status="success"
            return output
        except Error as exc:
            error_code=exc.code
            if exc.code=="session_expired":self.store.put("capabilities",self.tenant_id,"web_health",{"status":"session_expired","verified_at":now(),"adapter":"web_session"})
            raise
        except (ValueError,KeyError,TypeError):
            error_code="api_schema_changed"
            raise Error(error_code,"Web response does not match the reviewed schema") from None
        except httpx.TimeoutException:
            error_code="query_timeout"
            raise Error(error_code,"Authenticated Web read timed out; request completion is unknown") from None
        except httpx.HTTPError:
            error_code="network_unreachable"
            raise Error(error_code,"Authenticated Web read could not reach the tenant") from None
        finally:
            from .transport import Transport
            Transport(self.store,self.tenant_id).audit("web_"+operation,status,error_code,time.monotonic()-started,str(uuid4()),None,adapter="web_session")

    def refresh_cookies(self,session,jar):
        state=session.get("storage_state",{});original=state.get("cookies",[])
        by_key={(c["name"],c["domain"],c.get("path","/")):c for c in original}
        cookies=[c for c in original if not self.domain_matches(c.get("domain",""))]
        for cookie in jar.jar:
            if not self.domain_matches(cookie.domain):continue
            prior=by_key.get((cookie.name,cookie.domain,cookie.path),{})
            cookies.append({**prior,"name":cookie.name,"value":cookie.value,"domain":cookie.domain,"path":cookie.path,
                "expires":cookie.expires if cookie.expires is not None else prior.get("expires",-1),
                "secure":prior.get("secure",True),"httpOnly":prior.get("httpOnly",True),"sameSite":prior.get("sameSite","Lax")})
        if cookies!=original:self.store.refresh_secret(self.tenant_id,"web_session",{**session,"storage_state":{**state,"cookies":cookies}})

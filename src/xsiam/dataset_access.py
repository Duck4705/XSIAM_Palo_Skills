"""Session-scoped evidence of dataset query access, never an inferred UI lock."""
import hashlib
import json
import re
import time
from .errors import Error
from .models import now

ACCESS_TTL=300
DENIALS={"permission_denied","license_restricted"}


def binding(store,tenant,adapter):
    try:secret=store.secret(tenant,adapter)
    except Error:return None
    if not secret.get("verified_at"):return None
    identity={k:secret.get(k) for k in ("verified_at","mode","api_origin","console_origin")}
    return hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()


def record(store,tenant,adapter,dataset,status,query_id=None,source="query_result",reason=None):
    if status not in {"readable",*DENIALS}:return
    session=binding(store,tenant,adapter)
    if not session:return
    store.put("capabilities",tenant,f"dataset_access:{adapter}:{dataset}",{
        "status":status,"can_read":status=="readable","checked_at":now(),"source":source,
        "reason":reason or status,"query_id":query_id,"session_binding":session,"expires":time.time()+ACCESS_TTL})


def evidence(store,tenant,adapter,dataset):
    cached=store.get("capabilities",tenant,f"dataset_access:{adapter}:{dataset}")
    if cached and cached.get("expires",0)>time.time() and cached.get("session_binding")==binding(store,tenant,adapter):
        return {k:v for k,v in cached.items() if k not in {"session_binding","expires"}} | {"cached":True,"scope":"current_session"}
    return {"status":"unknown","can_read":None,"checked_at":None,"source":"not_checked",
            "reason":"No fresh query evidence for this session","query_id":None,"scope":"current_session"}


def list_datasets(store,tenant,adapter,limit=100,offset=0,dataset_names=None,check_access=False,access_check_limit=3,access_timeout_seconds=15):
    if type(check_access) is not bool or not 1<=access_check_limit<=5 or not 1<=access_timeout_seconds<=60:
        raise Error("invalid_input","Invalid dataset access-check budget")
    if dataset_names is not None and (not isinstance(dataset_names,list) or not 1<=len(dataset_names)<=20 or any(not isinstance(n,str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}",n) for n in dataset_names)):
        raise Error("invalid_input","Use 1..20 exact safe dataset names")
    reply=adapter.read("datasets",{"request_data":{}})["reply"]
    if not isinstance(reply,list) or any(not isinstance(row,dict) or not isinstance(row.get("dataset_name"),str) for row in reply):
        raise Error("api_schema_changed","Expected named dataset metadata")
    if dataset_names:
        if set(dataset_names)-{r["dataset_name"] for r in reply}:
            raise Error("dataset_not_found","A requested dataset is absent from this adapter catalog")
        reply=[row for row in reply if row["dataset_name"] in dataset_names]
    page=[dict(row) for row in reply[offset:offset+limit]]
    warnings=[];pending=[];attempts=0;deadline=time.monotonic()+access_timeout_seconds
    for row in page:
        name=row["dataset_name"];access=evidence(store,tenant,adapter.name,name)
        if check_access and attempts<access_check_limit and time.monotonic()<deadline:
            schema=store.get("metadata",tenant,name) or {}
            fields=schema.get("fields",{})
            field=schema.get("time_field") if schema.get("time_field") in fields else next(iter(fields),None)
            if not schema.get("verified_at") or not schema.get("source") or not field:
                access={**access,"status":"unknown","can_read":None,"source":"not_checked","reason":"verified_schema_unavailable","checked_at":None,"query_id":None}
            else:
                from .xql import XQLEngine
                attempts+=1
                try:
                    result=XQLEngine(store,tenant,adapter).search(f"dataset = {name} | fields {field} | limit 1",time_range="5m",limit=1,
                        timeout_seconds=max(1,min(60,int(deadline-time.monotonic()))))
                    access=evidence(store,tenant,adapter.name,name)
                    if result.get("status","success")=="success":access={**access,"cached":False,"source":"query_probe"}
                    if result.get("status")=="query_pending":
                        access={**access,"status":"query_pending","can_read":None,"checked_at":now(),"source":"query_probe","reason":"query_pending","query_id":result["query_id"]}
                        pending.append({"dataset":name,"query_id":result["query_id"]})
                        deadline=0  # Keep one pending-job budget; never submit another.
                except Error as exc:
                    access=evidence(store,tenant,adapter.name,name)
                    if exc.code not in DENIALS and not getattr(exc,"query_completed",False):
                        access={**access,"status":"unknown","can_read":None,"checked_at":now(),"source":"query_probe","reason":exc.code,"query_id":getattr(exc,"query_id",None)}
                    if exc.code in {"session_expired","login_required","tenant_mismatch"}:raise
                    if exc.code=="quota_exceeded":deadline=0
        elif check_access and access["status"]=="unknown":
            access["reason"]="access_check_budget_exhausted"
        row["read_access"]=access
    if check_access:warnings.append("Access checks create bounded XQL jobs (last 5m, one projected row); empty success still confirms query access")
    if pending:warnings.append("A query is pending; poll its existing query_id, do not resubmit")
    counts={}
    for row in page:counts[row["read_access"]["status"]]=counts.get(row["read_access"]["status"],0)+1
    return {"rows":page,"returned":len(page),"total":{"value":len(reply),"relation":"eq"},"truncated":offset+len(page)<len(reply),
            "is_partial":bool(pending),"warnings":warnings,"data":{"offset":offset,"pagination":"local_offset","access_summary":counts,
            "access_scope":"current_session_query_access_not_global_dataset_lock","access_cache_ttl_seconds":ACCESS_TTL,
            "access_checks_submitted":attempts,"pending_access_checks":pending}}

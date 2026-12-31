"""A deliberately small, fail-closed XQL grammar, not a general XQL parser."""
import json
import re
import time
from datetime import datetime, timedelta, timezone
from filelock import FileLock, Timeout
from .errors import Error
from .config import MAX_RANGE_DAYS

NAME = r"[A-Za-z_][A-Za-z0-9_.]*"
TOKENS = re.compile(r'\s*("(?:[^"\\]|\\["\\nrt])*"|\d+|[A-Za-z_][A-Za-z0-9_.]*|!=|<=|>=|[=<>(),|])')


def timeframe(start=None, end=None, time_range="24h"):
    try:
        if start or end:
            if not (start and end):
                raise ValueError()
            first, last = (datetime.fromisoformat(v.replace("Z", "+00:00")) for v in (start, end))
            if first.tzinfo is None or last.tzinfo is None:
                raise ValueError()
        else:
            m = re.fullmatch(r"([1-9][0-9]{0,3})([mhd])", time_range)
            if not m:
                raise ValueError()
            seconds = int(m[1]) * {"m": 60, "h": 3600, "d": 86400}[m[2]]
            last = datetime.now(timezone.utc)
            first = last - timedelta(seconds=seconds)
        result = {"from": int(first.timestamp()*1000), "to": int(last.timestamp()*1000)}
        validate_epoch_range(result)
        return result
    except (ValueError, OverflowError):
        raise Error("invalid_input", "Use timezone-aware start/end or a bounded relative range, maximum 31d") from None


def validate_epoch_range(value):
    if set(value) != {"from", "to"} or not all(type(v) is int for v in value.values()):
        raise Error("invalid_input", "Explicit absolute timeframe required")
    if not 0 < value["from"] < value["to"] or value["to"] - value["from"] > MAX_RANGE_DAYS * 86400000:
        raise Error("invalid_input", "Timeframe must be positive and at most 31 days")


def tokenize(query):
    if not isinstance(query, str) or len(query) > 16384:
        raise Error("query_policy_denied", "Query length exceeds policy")
    tokens, pos = [], 0
    while pos < len(query.rstrip()):
        m = TOKENS.match(query, pos)
        if not m:
            raise Error("query_policy_denied", "Only the documented restricted XQL grammar is supported")
        tokens.append(m[1])
        pos = m.end()
    return tokens


def validate_query(query, store, tenant):
    tokens = tokenize(query)
    stages, current = [], []
    for token in tokens:
        if token == "|":
            stages.append(current)
            current = []
        else:
            current.append(token)
    stages.append(current)
    if not stages or len(stages[0]) != 3 or stages[0][:2] != ["dataset", "="] or not re.fullmatch(NAME, stages[0][2]):
        raise Error("query_policy_denied", "Start with one explicit dataset = name")
    dataset = stages[0][2]
    metadata = store.get("metadata", tenant, dataset)
    if not metadata or not metadata.get("verified_at") or not metadata.get("source"):
        raise Error("dataset_not_found", "Import tenant-verified dataset/field metadata locally before querying")
    fields = metadata["fields"]
    for stage in stages[1:]:
        if not stage:
            raise Error("query_policy_denied", "Empty XQL stage")
        if stage[0] == "limit":
            if len(stage) != 2 or not stage[1].isdigit() or not 1 <= int(stage[1]) <= 1000:
                raise Error("query_policy_denied", "Limit must be 1 to 1000")
        elif stage[0] in {"fields", "sort"}:
            items = stage[1:]
            if stage[0] == "sort" and items[:1] in (["asc"], ["desc"]):
                items = items[1:]
            if not items or any((t != "," if i % 2 else t not in fields) for i, t in enumerate(items)) or len(items) % 2 == 0:
                raise Error("field_not_found", "Projection/sort requires verified field names")
        elif stage[0] == "filter":
            # field (=,!=,<,>,<=,>=) scalar joined with and/or. No functions/subqueries.
            parts = stage[1:]
            if not parts:
                raise Error("query_policy_denied", "Empty filter")
            index = 0
            while index < len(parts):
                if index + 2 >= len(parts) or parts[index] not in fields or parts[index+1] not in {"=", "!=", "<", ">", "<=", ">="}:
                    raise Error("query_policy_denied", "Filter requires a verified field, comparison and scalar")
                scalar = parts[index+2]
                if not (scalar.startswith('"') or scalar.isdigit() or scalar in {"true", "false", "null"}):
                    raise Error("query_policy_denied", "Unsupported filter scalar")
                declared = str(fields[parts[index]]).lower()
                if scalar != "null":
                    if declared in {"int", "integer", "number", "timestamp"} and not scalar.isdigit():
                        raise Error("invalid_xql", "Scalar type differs from verified field metadata")
                    if declared in {"string", "ip", "ipv4", "ipv6"} and not scalar.startswith('"'):
                        raise Error("invalid_xql", "String/IP field requires a quoted scalar")
                index += 3
                if index < len(parts):
                    if parts[index] not in {"and", "or"} or index+1 == len(parts):
                        raise Error("query_policy_denied", "Unsupported filter expression")
                    index += 1
        else:
            raise Error("query_policy_denied", "Allowed stages: filter, fields, sort, limit; unknown stages denied")
    return dataset


class XQLEngine:
    def __init__(self, store, tenant, adapter):
        self.store, self.tenant, self.adapter = store, tenant, adapter

    def search(self, query, start=None, end=None, time_range="24h", limit=100, timeout_seconds=60):
        if not 1 <= limit <= 1000 or not 1 <= timeout_seconds <= 120:
            raise Error("invalid_input", "Limit 1..1000; timeout 1..120 seconds")
        dataset = validate_query(query, self.store, self.tenant)
        window = timeframe(start, end, time_range)
        deadline = time.monotonic() + timeout_seconds
        try:
            with FileLock(str(self.store.root / (self.tenant + "-query.lock")), timeout=0):
                active = self.store.get("queries", self.tenant, "__active__")
                if active:
                    raise Error("quota_exceeded", "One pending or ambiguous query already holds this tenant budget; poll its ID")
                # Persist reservation BEFORE submitting: ambiguous failures never trigger duplicate jobs.
                self.store.put("queries", self.tenant, "__active__", {"state": "submitting", "created_at": time.time()})
                try:
                    query_id = self.adapter.read("xql_start", {"request_data": {"query": query+f" | limit {limit}", "tenants": [], "timeframe": window}}, timeout=min(timeout_seconds, 30))["reply"]
                except Error as exc:
                    self.record_access(dataset,exc.code,source="query_submission")
                    if exc.code in {"invalid_credentials", "permission_denied", "license_restricted", "invalid_xql", "rate_limited", "session_expired", "invalid_input", "unsupported_capability", "query_policy_denied", "dataset_not_found", "field_not_found"}:
                        self.release()
                    raise
                info = {"adapter": getattr(self.adapter,"name","public_api"), "dataset": dataset, "timeframe": window, "created_at": time.time()}
                self.store.put("queries", self.tenant, query_id, info)
                self.store.put("queries", self.tenant, "__active__", {"query_id": query_id})
        except Timeout:
            raise Error("quota_exceeded", "Another process holds this tenant query budget") from None
        delay = 0.25
        while True:
            if time.monotonic() >= deadline:
                return {"status": "query_pending", "query_id": query_id, "datasets": [dataset],
                        "language": "xql", "time_range": window, "timed_out": True,
                        "warnings": ["Polling budget exhausted; poll this query ID without resubmitting"]}
            result = self.results(query_id, limit, min(30, max(0.1, deadline-time.monotonic())))
            if result.get("status", "success") != "query_pending" or time.monotonic() >= deadline:
                return result
            time.sleep(min(delay, max(0, deadline - time.monotonic())))
            delay = min(delay * 2, 3)

    def release(self):
        with self.store.db() as db:
            db.execute("DELETE FROM queries WHERE tenant=? AND id='__active__'", (self.tenant,))

    def reconcile_submission(self, query, limit=100):
        """Recover an ambiguous Web submission only from exact server-side evidence.

        This does not submit, cancel, or delete a remote job. Normal result polling
        must still confirm completion before the tenant reservation is released.
        """
        if getattr(self.adapter,"name",None)!="web_session":
            raise Error("unsupported_capability","Query history reconciliation requires the Web adapter")
        if type(limit) is not int or not 1<=limit<=1000:
            raise Error("invalid_input","Limit must be 1..1000")
        dataset=validate_query(query,self.store,self.tenant)
        active=self.store.get("queries",self.tenant,"__active__")
        if not active or active.get("state")!="submitting":
            raise Error("invalid_input","No ambiguous submission requires reconciliation")
        rows=self.adapter.read("xql_history",{"request_data":{"query":query+f" | limit {limit}"}},timeout=30)["reply"]
        matches=[r for r in rows if abs(r["EXECUTION_TIMESTAMP"]/1000-active["created_at"])<=60]
        if len(matches)!=1:
            return {"status":"unresolved","matching_jobs":len(matches),"reservation_preserved":True}
        row=matches[0];duration=row.get("TIMEFRAME_DURATION_SECS");stamp=row["EXECUTION_TIMESTAMP"]
        if type(duration) is not int or not 0<duration<=MAX_RANGE_DAYS*86400:
            raise Error("api_schema_changed","Missing bounded query history timeframe")
        query_id=row["EXECUTION_ID"]
        info={"adapter":"web_session","dataset":dataset,"timeframe":{"from":stamp-duration*1000,"to":stamp},
              "created_at":stamp/1000,"recovered_from":"query_history"}
        with FileLock(str(self.store.root/(self.tenant+"-query.lock")),timeout=10):
            if self.store.get("queries",self.tenant,"__active__")!=active:
                raise Error("quota_exceeded","Query reservation changed during reconciliation")
            existing=self.store.get("queries",self.tenant,query_id)
            if existing and (existing.get("adapter")!="web_session" or existing.get("dataset")!=dataset):
                raise Error("tenant_mismatch","Recovered query conflicts with its existing binding")
            with self.store.db() as db:
                db.execute("INSERT OR REPLACE INTO queries VALUES(?,?,?)",(self.tenant,query_id,json.dumps(info)))
                db.execute("INSERT OR REPLACE INTO queries VALUES(?,?,?)",(self.tenant,"__active__",json.dumps({"query_id":query_id})))
        return {"status":"recovered","query_id":query_id,"server_status":row["STATUS"],"reservation_preserved":True}

    def results(self, query_id, limit=100, timeout=30):
        if not 1 <= limit <= 1000 or query_id == "__active__":
            raise Error("invalid_input", "Invalid result request")
        info = self.store.get("queries", self.tenant, query_id)
        if not info or info.get("adapter") != getattr(self.adapter,"name","public_api"):
            raise Error("tenant_mismatch", "Query ID is not bound to this tenant and adapter")
        try:
            reply = self.adapter.read("xql_results", {"request_data": {"query_id": query_id, "pending_flag": True, "limit": limit, "format": "json"}}, timeout=timeout)["reply"]
        except Error as exc:
            exc.query_id=query_id
            if getattr(exc,"query_completed",False):
                self.release_if_active(query_id)
                self.record_access(info["dataset"],"readable",query_id,source="query_status")
            else:self.record_access(info["dataset"],exc.code,query_id)
            raise
        status = reply["status"]
        base = {"query_id": query_id, "datasets": [info["dataset"]], "language": "xql", "time_range": info["timeframe"]}
        if status == "PENDING":
            return {**base, "status": "query_pending", "warnings": ["Poll this query ID; do not resubmit"]}
        self.release_if_active(query_id)
        if status == "FAIL":
            error=Error("invalid_xql", "XQL query failed; raw server error withheld")
            error.query_id=query_id
            raise error
        results = reply.get("results", {})
        rows = results.get("data", [])
        if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
            raise Error("api_schema_changed", "Expected XQL event objects")
        self.record_access(info["dataset"],"readable",query_id)
        total = reply.get("number_of_results")
        return {**base, "rows": rows[:limit], "returned": min(len(rows), limit),
                "total": {"value": total, "relation": "eq" if total is not None else "unknown"},
                "truncated": bool(results.get("stream_id")) or len(rows) > limit or (total is not None and total > min(len(rows), limit)),
                "is_partial": bool(results.get("stream_id")),
                "data": {k: reply[k] for k in ("query_cost", "remaining_quota") if k in reply}}

    def release_if_active(self,query_id):
        with FileLock(str(self.store.root / (self.tenant + "-query.lock")), timeout=10):
            active=self.store.get("queries",self.tenant,"__active__")
            if active and active.get("query_id")==query_id:self.release()

    def record_access(self,dataset,status,query_id=None,source="query_result"):
        from .dataset_access import record
        record(self.store,self.tenant,getattr(self.adapter,"name","public_api"),dataset,status,query_id,source)

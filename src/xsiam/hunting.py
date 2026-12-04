import ipaddress
import json
import re
import time
from urllib.parse import urlsplit, urlunsplit
from .errors import Error


def normalize_ioc(kind, value):
    value = value.strip()
    try:
        if kind in {"ipv4", "ipv6"}:
            address = ipaddress.ip_address(value)
            if address.version != (4 if kind == "ipv4" else 6):
                raise ValueError()
            return str(address)
        if kind in {"md5", "sha1", "sha256"}:
            if not re.fullmatch("[a-fA-F0-9]{%d}" % {"md5": 32, "sha1": 40, "sha256": 64}[kind], value):
                raise ValueError()
            return value.lower()
        if kind == "domain":
            result = value.rstrip(".").encode("idna").decode().lower()
            if len(result) > 253 or "." not in result or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", p) for p in result.split(".")):
                raise ValueError()
            return result
        if kind == "url":
            u = urlsplit(value)
            if u.scheme not in {"http", "https"} or not u.hostname or u.username or u.password or any(c.isspace() for c in value):
                raise ValueError()
            host = u.hostname.encode("idna").decode().lower()
            if ":" in host:
                host = f"[{host}]"
            netloc = host + (f":{u.port}" if u.port else "")
            return urlunsplit((u.scheme.lower(), netloc, u.path or "/", u.query, ""))
    except ValueError:
        pass
    raise Error("invalid_input", "Invalid IOC type or value")


def hunt(engine, store, tenant, iocs, time_range="24h", limit=100):
    if not 1 <= len(iocs) <= 20 or not 1 <= limit <= 1000:
        raise Error("invalid_input", "Hunt requires 1..20 IOCs and limit 1..1000")
    normalized = list(dict.fromkeys((i["type"], normalize_ioc(i["type"], i["value"])) for i in iocs))
    with store.db() as db:
        mappings = [(r[0], json.loads(r[1])) for r in db.execute("SELECT dataset,data FROM metadata WHERE tenant=?", (tenant,))]
    mappings=[(name,schema) for name,schema in mappings if schema.get("fields") and schema.get("verified_at") and schema.get("source")]
    if not any(schema.get("ioc_fields",{}).get(kind) for kind,_ in normalized for _,schema in mappings):
        raise Error("unsupported_capability","No verified dataset field mapping covers these IOC types")
    evidence, failed, skipped, searched, query_ids = [], [], [], [], []
    remaining = limit
    deadline = time.monotonic() + 120
    query_budget = 8
    for kind, value in normalized:
        for dataset, schema in mappings:
            fields = schema.get("ioc_fields", {}).get(kind, [])
            if not fields:
                skipped.append({"source": dataset, "reason": "No verified IOC field mapping", "type": kind})
                continue
            if remaining <= 0 or query_budget <= 0 or time.monotonic() >= deadline:
                skipped.append({"source": dataset, "reason": "Global result/query/time budget exhausted"})
                continue
            condition = " or ".join(f"{field} = {json.dumps(value, ensure_ascii=True)}" for field in fields)
            projection=list(dict.fromkeys(([schema["time_field"]] if schema.get("time_field") in schema["fields"] else [])+fields))
            query = f"dataset = {dataset} | filter {condition} | fields {', '.join(projection)} | limit {remaining}"
            source = {"dataset": dataset, "type": kind, "ioc": value}
            try:
                query_budget -= 1
                result = engine.search(query, time_range=time_range, limit=remaining, timeout_seconds=max(1, min(10, int(deadline-time.monotonic()))))
                query_ids.append(result["query_id"])
                searched.append({**source, "truncated": result.get("truncated", False), "is_partial":result.get("is_partial",False), "status": result.get("status", "success")})
                if result.get("status") == "query_pending":
                    failed.append({**source, "error": "query_pending", "query_id": result["query_id"]})
                    continue
                for row in result.get("rows", []):
                    evidence.append({"source": dataset, "query_id": result["query_id"], "ioc": value, "type": kind, "raw": row})
                remaining -= len(result.get("rows", []))
            except Error as exc:
                failed.append({**source, "error": exc.code, **({"query_id":exc.query_id} if getattr(exc,"query_id",None) else {})})
                if exc.code in {"tenant_mismatch", "permission_denied", "license_restricted", "invalid_credentials"}:
                    raise
    deduped = list({json.dumps(row, sort_keys=True): row for row in evidence}.values())
    return {"rows": deduped, "returned": len(deduped), "failed_sources": failed, "is_partial": bool(failed or skipped or any(s.get("is_partial") for s in searched)),
            "truncated": remaining == 0 or any(s.get("truncated") for s in searched),
            "data": {"iocs": [{"type": k, "value": v} for k, v in normalized], "searched_sources": searched,
                     "skipped_sources": skipped, "query_ids": query_ids, "assessment": "Indeterminate",
                     "coverage_limitations": ["Only locally verified dataset mappings searched", "No TI enrichment or Issues correlation is implied", "Empty results do not prove absence of compromise"]}}

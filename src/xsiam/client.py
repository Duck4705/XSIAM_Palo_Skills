import json
from .adapters import PublicApiAdapter, WebSessionAdapter
from .errors import Error
from .models import Result, Tenant, now
from .security import origin, redact
from .store import Store
from .transport import CONTRACTS
from .xql import XQLEngine, timeframe, validate_query
from .hunting import hunt, normalize_ioc

OPS = {"list_issues": "issues", "get_issue_details": "issues", "list_cases": "cases", "get_case_details": "cases",
       "list_endpoints": "endpoint", "get_endpoint_details": "endpoint", "list_assets": "assets", "get_asset_details": "asset",
       "list_datasets": "datasets", "get_indicator_details": "indicators", "health": "quota"}


class XSIAMClient:
    def __init__(self, store=None, http_transport=None):
        self.store = store or Store()
        self.http_transport = http_transport

    def call(self, operation, tenant_id=None, backend="auto", **args):
        result = Result(operation=operation, tenant_id=tenant_id)
        secrets = []
        try:
            if backend not in {"auto", "public_api", "web_session"}:
                raise Error("invalid_input", "Invalid backend")
            if operation == "list_tenants":
                result.rows = self.store.tenants()
                result.returned = len(result.rows)
                result.capability_status = "local"
            elif operation == "register_tenant":
                tenant = Tenant(tenant_id=tenant_id, tenant_name=args.get("tenant_name") or tenant_id,
                                console_url=args["console_url"], api_origin=args.get("api_origin"))
                origin(tenant.console_url, allow_path=True)
                if tenant.api_origin:
                    tenant.api_origin = origin(tenant.api_origin)
                self.store.put_tenant(tenant)
                result.data = tenant.model_dump()
                result.capability_status = "local"
            else:
                tenant = self.store.tenant(tenant_id)
                result.tenant_name = tenant["tenant_name"]
                if operation == "status":
                    result.data = self.status(tenant_id)
                    result.capability_status = "local"
                elif operation == "logout":
                    self.store.logout(tenant_id)
                    result.data = {"local_session_deleted": True, "remote_revoked": False}
                    result.capability_status = "local"
                elif operation == "login":
                    from .login_ui import launch
                    return launch(tenant_id)
                elif operation == "get_dataset_schema":
                    result.data = self.store.get("metadata", tenant_id, args["dataset"]) or {}
                    if not result.data:
                        raise Error("unsupported_capability", "No verified local schema; dataset metadata API does not supply field schema")
                    result.capability_status = "user_verified_metadata"
                elif operation == "check_xql":
                    dataset = validate_query(args["query"], self.store, tenant_id)
                    result.datasets = [dataset]
                    result.data = {"policy_valid": True, "server_syntax_verified": False, "timeframe": timeframe(args.get("start"), args.get("end"), args.get("time_range", "24h"))}
                    result.capability_status = "local_policy_only"
                else:
                    use_web = backend == "web_session"
                    if backend == "auto":
                        try:
                            self.store.secret(tenant_id, "public_api")
                        except Error as exc:
                            if exc.code not in {"login_required", "session_expired"}:
                                raise
                            self.store.secret(tenant_id, "web_session")
                            if operation not in {"health", "list_datasets", "list_issues", "get_issue_details", "list_cases", "get_case_details", "list_endpoints", "get_endpoint_details", "list_assets", "get_asset_details", "search_xql", "get_query_results", "hunt_ioc", "get_indicator_details"}:
                                raise Error("unsupported_capability", "Web session is authenticated, but this investigation route is not reviewed yet")
                            use_web = True
                    if use_web:
                        adapter = WebSessionAdapter(self.store, tenant_id, self.http_transport)
                        result.adapter = "web_session"
                        result.auth_mode = "browser"
                        if operation == "health":
                            output=adapter.read("health")
                            result.capability_status="verified"
                            result.verified_at=output["verified_at"]
                            result.data=output
                            return result.model_dump()
                    else:
                        credential = self.store.secret(tenant_id, "public_api")
                        secrets = [credential["key"], credential["key_id"]]
                        result.adapter = "public_api"
                        result.auth_mode = credential["mode"]
                        adapter = PublicApiAdapter(self.store, tenant_id, http_transport=self.http_transport)
                    if operation in {"search_xql", "get_query_results", "hunt_ioc"}:
                        engine = XQLEngine(self.store, tenant_id, adapter)
                        if operation == "search_xql":
                            output = engine.search(**args)
                        elif operation == "get_query_results":
                            output = engine.results(**args)
                        else:
                            output = hunt(engine, self.store, tenant_id, **args)
                        result = result.model_copy(update=output)
                        result.capability_status = "verified" if operation != "hunt_ioc" or output["data"]["searched_sources"] else "unknown"
                        result.verified_at = now() if result.capability_status == "verified" else None
                    else:
                        output = self.investigate(operation, adapter, **args)
                        result = result.model_copy(update=output)
                        cap = self.store.get("capabilities", tenant_id, ("web_" if use_web else "")+OPS[operation])
                        result.capability_status = cap["status"]
                        result.verified_at = cap["verified_at"]
        except Error as exc:
            result.status = "error"
            result.error = {"code": exc.code, "message": exc.message}
            if getattr(exc,"query_id",None):result.query_id=exc.query_id
            result.timed_out=exc.code=="query_timeout"
        except (ValueError, KeyError, TypeError):
            result.status = "error"
            result.error = {"code": "invalid_input", "message": "Invalid operation parameters"}
        except Exception:
            result.status = "error"
            result.error = {"code": "internal_error", "message": "Local operation failed; sensitive details withheld"}
        output = redact(result.model_dump(), secrets)
        if len(json.dumps(output).encode()) > 512 * 1024:
            return Result(operation=operation, tenant_id=tenant_id, status="error", error={"code": "response_too_large", "message": "Normalized output exceeds 512 KiB"}).model_dump()
        return output

    def status(self, tenant):
        adapters = {}
        for name in ("public_api", "web_session"):
            try:
                secret = self.store.secret(tenant, name)
                adapters[name] = {"authenticated": bool(secret.get("verified_at")), "verified_at": secret.get("verified_at")}
                cap=self.store.get("capabilities",tenant,"web_health") if name=="web_session" else None
                if cap and cap.get("status")=="session_expired" and cap.get("verified_at","")>secret.get("verified_at",""):
                    adapters[name].update(authenticated=False,error="session_expired")
            except Error as exc:
                adapters[name] = {"authenticated": False, "error": exc.code}
        return {"authenticated": any(item["authenticated"] for item in adapters.values()), "adapters": adapters,
                "capabilities": {op: self.store.get("capabilities", tenant, op) or {"status": "documented_not_tenant_verified", "adapter": "public_api"} for op in CONTRACTS},
                "web_capabilities": self.web_capabilities(tenant)}

    def web_capabilities(self,tenant):
        from .web_session import WEB_ROUTES
        operations={**OPS,"search_xql":"xql_start","get_query_results":"xql_results","hunt_ioc":"xql_start"}
        return {tool:self.store.get("capabilities",tenant,"web_"+route) or
                {"status":"reviewed_not_tested" if route in WEB_ROUTES or route=="xql_results" else "unsupported_capability"}
                for tool,route in operations.items() if tool!="health"} | {
                "health":self.store.get("capabilities",tenant,"web_health") or {"status":"reviewed_not_tested"}}

    def investigate(self, operation, adapter, limit=100, offset=0, time_range="24h", **args):
        if operation not in OPS:
            raise Error("unsupported_capability", "No reviewed operation implementation")
        if not 1 <= limit <= 1000 or offset < 0:
            raise Error("invalid_input", "Invalid pagination")
        op = OPS[operation]
        if op=="datasets":
            from .dataset_access import list_datasets
            return list_datasets(self.store,adapter.tenant,adapter,limit=limit,offset=offset,**args)
        filters = []
        window = None
        payload = {"request_data": {"search_from": offset, "search_to": offset+limit}}
        if op in {"issues", "cases"}:
            field = "observation_time" if op == "issues" else "creation_time"
            id_name = "issue_id" if op == "issues" else "case_id"
            if args.get(id_name) is not None:
                value=str(args[id_name]) if op=="issues" and getattr(adapter,"name","public_api")=="web_session" else int(args[id_name])
                filters.append({"field": "id" if op == "issues" else "case_id", "operator": "in", "value": [value]})
            else:
                window = timeframe(args.get("start"), args.get("end"), time_range)
                filters.extend({"field": field, "operator": operator, "value": window[key]} for operator, key in (("gte", "from"), ("lte", "to")))
            for name, field in (("severity", "severity"), ("status", "status.progress" if op == "issues" else "status_progress"), ("hostname", "asset_names")):
                if args.get(name):
                    value = args[name]
                    if name == "severity":
                        value = value.upper() if op == "issues" else value.lower()
                    filters.append({"field": field, "operator": "contains" if op == "cases" and name == "hostname" else "in", "value": [value]})
            if args.get("detection_method"):
                if op != "issues":
                    raise Error("unsupported_capability", "Cases do not expose this detection filter")
                filters.append({"field": "detection.method", "operator": "in", "value": [args["detection_method"]]})
            for name,field in (("exclude_categories","category"),("exclude_detection_methods","detection.method"),("exclude_statuses","status.progress")):
                values=args.get(name,[])
                if values:
                    if op!="issues" or getattr(adapter,"name",None)!="web_session":
                        raise Error("unsupported_capability","Issue exclusions are reviewed for Web sessions only")
                    for value in values:
                        if not isinstance(value,str) or not 1<=len(value)<=200:raise Error("invalid_input","Invalid issue exclusion")
                        filters.append({"field":field,"operator":"not_in","value":[value]})
        elif op == "endpoint":
            for name, field in (("endpoint_id", "endpoint_id_list"), ("hostname", "hostname"), ("ip", "ip_list")):
                if args.get(name):
                    filters.append({"field": field, "operator": "in", "value": [args[name]]})
        elif op == "indicators":
            value = normalize_ioc(args["ioc_type"], args["value"])
            filters.append({"field": "indicator", "operator": "EQ", "value": value})
        if filters:
            payload["request_data"]["filters"] = filters
        if op in {"datasets", "quota"}:
            payload = {"request_data": {}} if op == "datasets" else {}
        raw = adapter.read(op, {} if op == "asset" else payload, path_id=args.get("asset_id"))
        reply = raw.get("reply", raw)
        total = None
        if op in {"issues", "cases"}:
            rows = reply["DATA"]
            # TOTAL_COUNT is the unfiltered population; FILTER_COUNT can describe this page.
            # Do not claim a matching total without a verified semantic contract.
        elif op == "endpoint":
            rows, total = reply["endpoints"], reply.get("total_count")
        elif op == "assets":
            rows, total = reply["data"], reply.get("metadata", {}).get("total_count")
        elif op == "asset":
            rows = raw["data"]
        elif op == "indicators":
            rows, total = raw["objects"], raw.get("objects_count")
        elif op == "datasets":
            total=len(reply)
            rows = reply[offset:offset+limit]
        else:
            return {"data": reply}
        binding = {"get_issue_details": ("id", args.get("issue_id")),
                   "get_case_details": ("case_id", args.get("case_id")),
                   "get_endpoint_details": ("endpoint_id", args.get("endpoint_id")),
                   "get_asset_details": ("xdm.asset.id", args.get("asset_id"))}.get(operation)
        if binding and any(str(row.get(binding[0])) != str(binding[1]) for row in rows):
            raise Error("tenant_mismatch", "Returned entity does not match the exact requested identity; stop investigation")
        result = {"rows": rows[:limit], "returned": min(len(rows), limit), "total": {"value": total, "relation": "eq" if total is not None else "unknown"},
                  "truncated": len(rows) > limit or (total is not None and offset + limit < total),
                  "data": {"offset": offset, "pagination": "local_offset" if op=="datasets" else "none" if op=="asset" else "offset"}}
        if window:
            result["time_range"] = window
        if raw.get("_warnings"):
            result["warnings"]=raw["_warnings"]
        if len(rows) >= limit and total is None:
            result.setdefault("warnings", []).append("Page limit reached; matching total unknown")
        if operation == "get_case_details" and rows:
            case_id = str(args["case_id"])
            sections = {}
            failures = []
            for section, request in (("case_artifacts", {}), ("case_timeline", {"request_data": {"search_from": 0, "search_to": limit}})):
                try:
                    sections[section] = adapter.read(section, request, path_id=case_id)
                    if section == "case_artifacts" and any(str(item.get("case_id")) != case_id for item in sections[section]):
                        raise Error("tenant_mismatch", "Case artifact identity mismatch")
                    if section == "case_timeline":
                        timeline = sections[section]["reply"]
                        timeline_rows = timeline["DATA"]
                        if timeline.get("TOTAL_COUNT", len(timeline_rows)) > len(timeline_rows):
                            result["truncated"] = True
                            result.setdefault("warnings", []).append("Case timeline is a bounded page; additional records exist")
                except Error as exc:
                    if exc.code == "tenant_mismatch":
                        raise
                    failures.append({"source": section, "error": exc.code})
            result["data"].update(sections)
            result["data"]["related_issues"] = {"status": "unsupported_capability", "reason": "No reviewed case-ID filter for issue/search"}
            result["failed_sources"] = failures
            result["is_partial"] = bool(failures)
        return result

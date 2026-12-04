"""The sole credentialed HTTP boundary. No caller supplies a URL or method."""
import copy
import json
import logging
import logging.handlers
import random
import ssl
import time
from uuid import uuid4
from importlib.resources import files
import httpx
import jsonschema
from .auth import headers
from .config import MAX_BYTES
from .errors import Error
from .security import identifier, origin

CONTRACTS = json.loads(files("xsiam").joinpath("contracts.json").read_text(encoding="utf-8"))


def schema_for(contract, direction):
    schema = copy.deepcopy(contract[direction])
    schema["components"] = copy.deepcopy(contract["components"])

    def visit(node):
        if isinstance(node, dict):
            if node.pop("nullable", False) and isinstance(node.get("type"), str):
                node["type"] = [node["type"], "null"]
            if direction == "request" and node.get("type") == "object":
                node["additionalProperties"] = False
            for v in list(node.values()):
                visit(v)
        elif isinstance(node, list):
            for v in node:
                visit(v)
    visit(schema)
    return schema


class Transport:
    def __init__(self, store, tenant_id, credential=None, http_transport=None):
        self.store, self.tenant_id = store, tenant_id
        self.tenant = store.tenant(tenant_id)
        self.credential = credential
        self.http_transport = http_transport

    def request(self, operation, body=None, path_id=None, timeout=30):
        if operation not in CONTRACTS:
            raise Error("unsupported_capability", "Operation is outside the reviewed read allowlist")
        contract = CONTRACTS[operation]
        body = body if body is not None else {}
        if len(json.dumps(body).encode("utf-8")) > MAX_BYTES:
            raise Error("invalid_input", "Request payload exceeds the local size budget")
        try:
            jsonschema.validate(body, schema_for(contract, "request"))
        except jsonschema.ValidationError:
            raise Error("invalid_input", "Request does not match the reviewed operation schema") from None
        if operation in {"issues", "cases", "endpoint", "assets", "indicators", "case_timeline"}:
            d = body.get("request_data", {})
            first, last = d.get("search_from", 0), d.get("search_to", 100)
            if not (0 <= first < last and last - first <= 1000):
                raise Error("invalid_input", "Pagination must request 1 to 1000 rows")
        if operation == "xql_start":
            from .xql import validate_query, validate_epoch_range
            d = body["request_data"]
            validate_query(d["query"], self.store, self.tenant_id)
            validate_epoch_range(d.get("timeframe", {}))
            if d.get("tenants") not in (None, []):
                raise Error("tenant_mismatch", "Cross-tenant queries are not enabled")
        if operation == "xql_results":
            d = body["request_data"]
            if not self.store.get("queries", self.tenant_id, d["query_id"]):
                raise Error("tenant_mismatch", "Query was not submitted by this tenant profile")
            if d.get("pending_flag") is not True or d.get("format") != "json" or not 1 <= d.get("limit", 0) <= 1000:
                raise Error("invalid_input", "Only bounded nonblocking JSON result reads are allowed")
        route = contract["route"]
        if "{" in route:
            safe_id = identifier(path_id)
            if "case-id" in route and not safe_id.isdigit():
                raise Error("invalid_input", "Case ID must be numeric")
            route = route.replace("{case-id}", safe_id).replace("{id}", safe_id)
        if not self.tenant.get("api_origin"):
            raise Error("login_required", "An explicit API origin must be configured locally at login")
        api_origin = origin(self.tenant["api_origin"])
        credential = self.credential or self.store.secret(self.tenant_id, "public_api")
        if credential.get("api_origin") != api_origin:
            raise Error("tenant_mismatch", "Credential destination does not match profile")
        started = time.monotonic()
        request_id = str(uuid4())
        status = "error"
        error = None
        try:
            with httpx.Client(verify=True, follow_redirects=False, trust_env=False,
                              transport=self.http_transport, timeout=min(max(timeout, 0.1), 30)) as client:
                for attempt in range(3):
                    # New advanced signature for every request, including safe retries.
                    auth = headers(credential["key_id"], credential["key"], credential["mode"])
                    with client.stream(contract["method"], api_origin + route, headers=auth,
                                       json=body if contract["method"] == "POST" else None) as response:
                        if response.status_code == 429:
                            if operation == "xql_start" or attempt == 2:
                                raise Error("rate_limited", "Tenant API rate limit; do not blindly resubmit a query")
                            time.sleep(min(2 ** attempt + random.random(), 4))
                            continue
                        if 300 <= response.status_code < 400:
                            raise Error("session_expired", "Redirect rejected; credentials were not forwarded")
                        codes = {401: "invalid_credentials", 402: "license_restricted", 403: "permission_denied", 404: "unsupported_capability"}
                        if response.status_code in codes:
                            raise Error(codes[response.status_code], "API rejected this authenticated read; check key, role, license, and tenant")
                        if response.status_code >= 400:
                            raise Error("invalid_xql" if operation.startswith("xql") and response.status_code == 400 else "api_error", "API rejected the request")
                        if "application/json" not in response.headers.get("content-type", "").lower():
                            raise Error("session_expired", "Expected JSON; HTML/login pages do not validate a session")
                        payload = bytearray()
                        for chunk in response.iter_bytes():
                            payload.extend(chunk)
                            if len(payload) > MAX_BYTES:
                                raise Error("response_too_large", "API response exceeds 512 KiB; narrow the scope")
                        try:
                            data = json.loads(payload)
                            jsonschema.validate(data, schema_for(contract, "response"))
                            self.validate_shape(operation, data)
                        except (ValueError, jsonschema.ValidationError, KeyError, TypeError):
                            raise Error("api_schema_changed", "Response does not match the reviewed read schema") from None
                        status = "success"
                        return data
        except Error as exc:
            error = exc.code
            raise
        except httpx.HTTPError as exc:
            cause = exc
            is_tls = False
            while cause:
                is_tls |= isinstance(cause, ssl.SSLError)
                cause = cause.__cause__
            error = "tls_error" if is_tls else "network_unreachable"
            raise Error(error, "TLS/network request failed; query submission is not automatically retried") from None
        finally:
            self.audit(operation, status, error, time.monotonic() - started, request_id,
                       body.get("request_data", {}).get("query_id") if operation == "xql_results" else None)

    @staticmethod
    def validate_shape(op, data):
        if op in {"issues", "cases", "case_timeline"}:
            if not isinstance(data["reply"]["DATA"], list):
                raise ValueError()
        elif op in {"endpoints", "datasets"}:
            if not isinstance(data["reply"], list):
                raise ValueError()
        elif op == "endpoint":
            if not isinstance(data["reply"]["endpoints"], list):
                raise ValueError()
        elif op == "assets":
            if not isinstance(data["reply"]["data"], list):
                raise ValueError()
        elif op == "asset":
            if not isinstance(data["data"], list):
                raise ValueError()
        elif op == "indicators":
            if not isinstance(data["objects"], list):
                raise ValueError()
        elif op == "xql_start":
            identifier(data["reply"])
        elif op == "xql_results":
            if data["reply"]["status"] not in {"PENDING", "SUCCESS", "FAIL"}:
                raise ValueError()
            if data["reply"]["status"] == "SUCCESS" and not isinstance(data["reply"].get("results"), dict):
                raise ValueError()
            if data["reply"]["status"] == "SUCCESS":
                results = data["reply"]["results"]
                if "data" not in results and not isinstance(results.get("stream_id"), str):
                    raise ValueError()
        elif op == "quota":
            if not isinstance(data["reply"].get("used_quota"), (int, float)):
                raise ValueError()

    def audit(self, operation, status, error, duration, request_id, query_id, adapter="public_api"):
        # Fixed keys only: no response, query, auth header or exception text.
        from filelock import FileLock
        with FileLock(str(self.store.root / "audit.lock"), timeout=10):
            handler = logging.handlers.RotatingFileHandler(self.store.root / "audit.jsonl", maxBytes=1024*1024, backupCount=7, encoding="utf-8")
            try:
                record = logging.LogRecord("audit", logging.INFO, "", 0, json.dumps({"timestamp": time.time(), "request_id": request_id, "tenant_id": self.tenant_id, "operation": operation, "adapter": adapter, "duration": round(duration, 3), "query_id": query_id, "result_count": None, "status": status, "error_code": error, "fallback_reason": None}), (), None)
                handler.emit(record)
            finally:
                handler.close()

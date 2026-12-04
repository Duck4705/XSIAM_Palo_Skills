"""Passive verification of an explicitly reviewed console session read.

No HTTP requests, secret extraction or runtime route discovery are performed here.
The local review contract is not accepted from MCP/CLI login parameters.
"""
import json
import re
from urllib.parse import urlsplit
import jsonschema
from .browser import VerifiedLogin
from .errors import Error
from .security import origin

CONTRACT_KEY = "__web_login_verifier__"
SESSION_READ_PATH = "/api/jwt/"
SESSION_READ_HEADERS={"x-csrf-token","x-xsrf-token","x-xdr-request-token","x-requested-with","version","timeoffset","timezone"}


def reviewed_identity_contract(console_url, reviewed_at):
    """Schema reviewed from an authorized console session on 2026-11-29.

    Enable per tenant after review; no customer origin/identity is bundled.
    This endpoint returns identity claims as JSON, never export its raw body.
    """
    return {"console_origin": origin(console_url, allow_path=True), "path": SESSION_READ_PATH,
            "method": "GET", "purpose": "authenticated_session_read", "reviewed_at": reviewed_at,
            "response_schema": {"type": "object",
                "required": ["email", "cortexTenantId", "login_time", "expiry", "user_type"],
                "properties": {"email": {"type": "string", "minLength": 3},
                    "cortexTenantId": {"type": "string"},
                    "login_time": {"type": "integer"},
                    "expiry": {"type": "integer"},
                    "user_type": {"type": "string"}}}}


class ReviewedSessionVerifier:
    def __init__(self, tenant_id, console_url, contract):
        self.tenant_id = tenant_id
        self.console_origin = origin(console_url, allow_path=True)
        self.contract = contract
        self.evidence = None
        self.error = None
        self.read_headers = {}
        path = contract.get("path", "")
        if (not contract.get("reviewed_at") or contract.get("purpose") != "authenticated_session_read"
                or contract.get("method") != "GET" or path != SESSION_READ_PATH
                or not path.startswith("/") or path.startswith("//")
                or re.search(r"[\\%?#\s]", path) or ".." in path
                or not contract.get("response_schema", {}).get("required")):
            raise Error("unsupported_capability", "A reviewed authenticated-read contract is required")
        if contract.get("console_origin") != self.console_origin:
            raise Error("tenant_mismatch", "Session verifier belongs to another console origin")
        try:
            jsonschema.Draft7Validator.check_schema(contract["response_schema"])
        except jsonschema.SchemaError:
            raise Error("api_schema_changed", "Invalid reviewed session response schema") from None

    def attach(self, context):
        context.on("response", self.observe)

    def observe(self, response):
        try:
            u = urlsplit(response.url)
            request = response.request
            observed_origin = f"{u.scheme}://{u.netloc}"
            if observed_origin==self.console_origin and callable(getattr(request,"all_headers",None)):
                self.read_headers.update({k:v for k,v in request.all_headers().items() if k.lower() in SESSION_READ_HEADERS})
            if (observed_origin != self.console_origin or u.path != self.contract["path"]
                    or u.query or u.fragment or request.method != self.contract["method"]):
                return
            if response.status != 200 or "application/json" not in response.headers.get("content-type", "").lower():
                return
            body = response.body()
            if len(body) > 512 * 1024:
                self.error = Error("response_too_large", "Session read exceeds validation budget")
                return
            data = json.loads(body)
            jsonschema.validate(data, self.contract["response_schema"])
            for binding in self.contract.get("tenant_bindings", []):
                item = data
                for key in binding["path"]:
                    item = item[key]
                if item != binding["expected"]:
                    self.error = Error("tenant_mismatch", "Authenticated session has a different tenant context")
                    return
            self.evidence = VerifiedLogin(self.tenant_id, self.console_origin, True, True, True)
        except (ValueError, KeyError, TypeError, jsonschema.ValidationError):
            self.error = Error("api_schema_changed", "Reviewed authenticated session response no longer matches its schema")
        except Exception:
            self.error = Error("session_validation_failed", "Could not validate the reviewed session read")

    def __call__(self, context):
        if self.error:
            raise self.error
        return self.evidence


def tenant_verifier(store, tenant_id):
    contract = store.get("metadata", tenant_id, CONTRACT_KEY)
    if not contract:
        return None
    profile = store.tenant(tenant_id)
    return ReviewedSessionVerifier(tenant_id, profile["console_url"], contract)

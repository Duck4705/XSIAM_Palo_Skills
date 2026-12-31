"""Dedicated ephemeral browser, manual SSO/MFA only. No personal profiles."""
import time
from dataclasses import dataclass
from .errors import Error
from .models import Result, now


@dataclass(frozen=True)
class VerifiedLogin:
    """Evidence supplied only by a trusted, tenant-specific authenticated-read verifier.

    No cookie, token, password or raw response belongs in this object.
    URL/HTML heuristics are not a substitute for the reviewed verifier.
    """
    tenant_id: str
    console_origin: str
    authenticated_read: bool
    response_schema_valid: bool
    tenant_context_valid: bool


def verified_result(evidence, tenant_id, console_origin):
    if not isinstance(evidence, VerifiedLogin):
        raise Error("api_schema_changed", "Login verifier returned invalid evidence")
    if evidence.tenant_id != tenant_id or evidence.console_origin != console_origin or not evidence.tenant_context_valid:
        raise Error("tenant_mismatch", "Browser login evidence does not match this tenant")
    if evidence.authenticated_read is not True or evidence.response_schema_valid is not True:
        raise Error("api_schema_changed", "Login requires a schema-validated authenticated read")
    return Result(operation="login", tenant_id=tenant_id, adapter="web_session", auth_mode="browser",
                  capability_status="verified", verified_at=now(),
                  data={"session_persisted": False},
                  warnings=["Browser closed after verification; reusable web-session persistence is not configured"]).model_dump()


def manual_login(console_url, timeout_seconds=120, cancelled=None, factory=None, *, tenant_id=None, verifier=None,
                 store=None, persist_session=False):
    from playwright.sync_api import sync_playwright
    from .security import origin
    console_origin = origin(console_url, allow_path=True)
    if verifier is not None and not tenant_id:
        raise Error("invalid_input", "Browser verification requires an explicit tenant ID")
    factory = factory or sync_playwright
    try:
        with factory() as p:
            browser = p.chromium.launch(headless=False)
            try:
                context = browser.new_context(ignore_https_errors=False, accept_downloads=False)
                if verifier is None and tenant_id:
                    from .store import Store
                    from .web_login import tenant_verifier
                    store = store or Store()
                    verifier = tenant_verifier(store, tenant_id)
                if verifier is not None and hasattr(verifier, "attach"):
                    verifier.attach(context)
                page = context.new_page()
                page.goto(console_url, wait_until="domcontentloaded", timeout=30000)
                deadline = time.monotonic() + min(timeout_seconds, 300)
                while time.monotonic() < deadline:
                    if cancelled and cancelled.is_set():
                        raise Error("login_cancelled", "Browser login cancelled; previous session preserved")
                    if page.is_closed() or not browser.is_connected():
                        raise Error("login_cancelled", "Browser closed; previous session preserved")
                    # A verifier returns None while waiting for manual SSO/MFA.
                    # It must be reviewed code, not agent-provided JS, a URL heuristic,
                    # or an arbitrary endpoint supplied through MCP arguments.
                    if verifier is not None:
                        evidence = verifier(context)
                        if cancelled and cancelled.is_set():
                            raise Error("login_cancelled", "Browser login cancelled; previous session preserved")
                        if evidence is not None:
                            result = verified_result(evidence, tenant_id, console_origin)
                            if persist_session:
                                if store is None:
                                    from .store import Store
                                    store = Store()
                                # State is never returned or written as plaintext. Save
                                # before closing so another MCP/CLI process can reuse it.
                                store.save_secret(tenant_id, "web_session", {
                                    "console_origin": console_origin, "mode": "browser",
                                    "verified_at": result["verified_at"], "storage_state": context.storage_state(),
                                    "read_headers":getattr(verifier,"read_headers",{})})
                                result["data"]["session_persisted"] = True
                                result["warnings"] = []
                            # finally closes browser before the caller receives success.
                            return result
                    # Do not read passwords, OTPs, cookies, or infer success from URL/HTML.
                    page.wait_for_timeout(200)
                message = ("Manual login window expired before an authenticated read was verified"
                           if verifier is not None else
                           "Manual login window expired; no reviewed web read verifier is configured")
                raise Error("login_timeout", message)
            finally:
                browser.close()
    except Error:
        raise
    except Exception:
        raise Error("browser_unavailable", "Browser could not start or navigate; install Playwright Chromium") from None

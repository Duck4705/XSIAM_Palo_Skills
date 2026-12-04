"""Native local dialog: no secret-bearing HTTP form, chat or command arguments."""
import json
import os
import subprocess
import sys
import threading
from .errors import Error
from .models import Result, now
from .security import origin
from .store import Store
from .transport import Transport


def validate_api_login(store, tenant_id, key_id, key, api_origin, mode, http_transport=None, cancelled=None):
    profile = store.tenant(tenant_id)
    destination = origin(api_origin)
    if profile.get("api_origin") and destination != profile["api_origin"]:
        raise Error("tenant_mismatch", "Entered API origin differs from registered tenant")
    candidate = {"key_id": key_id, "key": key, "mode": mode, "api_origin": destination, "verified_at": now()}
    transport = Transport(store, tenant_id, candidate, http_transport)
    # User explicitly supplies destination in native dialog; never derive it from console URL.
    transport.tenant = {**profile, "api_origin": destination}
    transport.request("quota", {})
    if cancelled is not None and cancelled.is_set():
        raise Error("login_cancelled", "Login cancelled before committing credentials; previous session preserved")
    store.save_secret(tenant_id, "public_api", candidate)
    profile.update(api_origin=destination, auth_mode=mode, last_verified_at=candidate["verified_at"])
    with store.db() as db:
        db.execute("UPDATE tenants SET data=? WHERE id=?", (json.dumps(profile), tenant_id))
    store.put("capabilities", tenant_id, "quota", {"status": "verified", "verified_at": candidate["verified_at"], "adapter": "public_api"})
    return Result(operation="login", tenant_id=tenant_id, adapter="public_api", auth_mode=mode,
                  capability_status="verified", verified_at=candidate["verified_at"],
                  warnings=["Validated JSON quota read at the explicitly supplied tenant API origin; remote tenant ID not discovered"]).model_dump()


def launch(tenant_id):
    try:
        options={}
        if os.name=="nt":
            startup=subprocess.STARTUPINFO()
            startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow=1  # Explicit interactive UI, not an inherited hidden MCP window.
            options={"startupinfo":startup,"creationflags":subprocess.CREATE_NO_WINDOW}
        process = subprocess.run([sys.executable, "-m", "xsiam.login_ui", tenant_id], capture_output=True, text=True, timeout=330,**options)
        output = json.loads(process.stdout)
        return Result.model_validate(output).model_dump()
    except subprocess.TimeoutExpired:
        raise Error("login_timeout", "Local login dialog timed out; previous session preserved") from None
    except Exception:
        raise Error("login_ui_unavailable", "Native dialog unavailable; install a Python distribution with Tk support") from None


def dialog(tenant_id):
    import tkinter as tk
    from tkinter import ttk
    from .browser import manual_login
    store = Store()
    profile = store.tenant(tenant_id)
    def stage(value):
        store.put("capabilities",tenant_id,"login_ui",{"status":value,"verified_at":now()})
    stage("creating_window")
    result = Result(operation="login", tenant_id=tenant_id, status="error", error={"code": "login_cancelled", "message": "Login cancelled; previous session preserved"}).model_dump()
    root = tk.Tk()
    stage("window_created")
    root.title("XSIAM_Palo_Skills — local login")
    root.geometry("600x370")
    # MCP hosts can start their subprocesses hidden; explicitly map this dialog.
    root.after_idle(lambda: show_dialog(root))
    ttk.Label(root, text="Secrets stay in this local window. Browser SSO/MFA is manual.").pack(pady=8)
    mode = tk.StringVar(value="standard")
    ttk.Combobox(root, textvariable=mode, values=["standard", "advanced"], state="readonly").pack()
    values = {}
    for label, name, hidden in (("API FQDN (https://...)", "api_origin", False), ("API Key ID", "key_id", False), ("API Key", "key", True)):
        ttk.Label(root, text=label).pack()
        entry = ttk.Entry(root, width=65, show="*" if hidden else "")
        entry.pack()
        values[name] = entry
    values["api_origin"].insert(0, profile.get("api_origin") or "")
    from .web_login import tenant_verifier
    reviewed_browser_login = tenant_verifier(store, tenant_id) is not None
    status = tk.StringVar(value=("Browser and this window close automatically after verified login."
                                if reviewed_browser_login else
                                "Browser session verification has not been reviewed for this tenant."))
    ttk.Label(root, textvariable=status, wraplength=570).pack(pady=8)
    done = threading.Event()
    mailbox = []

    def work(browser=False):
        credentials = {k: v.get() for k, v in values.items()}
        selected = mode.get()
        for entry in values.values():
            entry.delete(0, tk.END)
        def task():
            try:
                if browser:
                    mailbox.append(manual_login(profile["console_url"], tenant_id=tenant_id, cancelled=done,
                                                store=store, persist_session=True, timeout_seconds=300))
                else:
                    mailbox.append(validate_api_login(store, tenant_id, mode=selected, cancelled=done, **credentials))
            except Error as exc:
                mailbox.append(Result(operation="login", tenant_id=tenant_id, status="error", error={"code": exc.code, "message": exc.message}).model_dump())
            except Exception:
                mailbox.append(Result(operation="login", tenant_id=tenant_id, status="error", error={"code": "internal_error", "message": "Login failed; previous session preserved"}).model_dump())
            finally:
                credentials.clear()
        for button in buttons:
            button.configure(state="disabled")
        status.set("Waiting for manual Browser + MFA (up to 300s)" if browser else "Validating authenticated read…")
        threading.Thread(target=task, daemon=True).start()

    def poll():
        nonlocal result
        if mailbox:
            result = mailbox.pop()
            done.set()
            root.destroy()
            return
        root.after(100, poll)

    def cancel():
        done.set()
        root.destroy()

    buttons = [ttk.Button(root, text="Login with API Key", command=lambda: work(False)),
               ttk.Button(root, text="Browser + manual MFA", command=lambda: work(True))]
    for button in buttons:
        button.pack(pady=3)
    root.protocol("WM_DELETE_WINDOW", cancel)
    root.after(310000, cancel)
    poll()
    stage("waiting_for_input")
    root.mainloop()
    stage("closed")
    return result


def show_dialog(root):
    root.deiconify()
    root.lift()
    root.attributes("-topmost",True)
    root.after(1000,lambda:root.attributes("-topmost",False))


if __name__ == "__main__":
    try:
        print(json.dumps(dialog(sys.argv[1])))
    except Exception:
        print(Result(operation="login", status="error", error={"code": "login_ui_unavailable", "message": "Python Tk native UI is unavailable"}).model_dump_json())

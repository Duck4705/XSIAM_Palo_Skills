"""Native local dialog: no secret-bearing HTTP form, chat or command arguments."""
import json
import os
import subprocess
import sys
import threading
import tempfile
import time
from pathlib import Path
from filelock import FileLock, Timeout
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
    store = Store()
    store.tenant(tenant_id)
    # Serialize the native chooser across independent MCP/CLI processes.
    try:
        with FileLock(str(store.root / f"login-{tenant_id}.lock"), timeout=0):
            return _launch_dialog(tenant_id)
    except Timeout:
        raise Error("login_in_progress", "A login window is already open for this tenant") from None


def _stop_dialog(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        # A Windows venv executable can own a second Python process.
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=subprocess.CREATE_NO_WINDOW, timeout=10)
    else:
        process.kill()
    process.communicate(timeout=10)


def _launch_dialog(tenant_id):
    process = None
    try:
        options={}
        if os.name=="nt":
            startup=subprocess.STARTUPINFO()
            startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow=1  # Explicit interactive UI, not an inherited hidden MCP window.
            startup.lpDesktop = "winsta0\\default"
            options={"startupinfo":startup,"creationflags":subprocess.CREATE_NO_WINDOW}
        with tempfile.TemporaryDirectory(prefix="xsiam-login-") as directory:
            ready = Path(directory) / "ready"
            process = subprocess.Popen(
                [sys.executable, "-m", "xsiam.login_ui", tenant_id, "--ready-file", str(ready)],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, **options)
            deadline = time.monotonic() + 15
            while not ready.exists() and process.poll() is None:
                if time.monotonic() >= deadline:
                    raise Error("login_ui_unavailable", "Login chooser did not become visible within 15 seconds; no browser was opened")
                time.sleep(0.05)
            if not ready.exists():
                raise Error("login_ui_unavailable", "Login chooser exited before displaying its options")
            stdout, _ = process.communicate(timeout=330)
            if process.returncode != 0:
                raise Error("login_ui_unavailable", "Login chooser exited unexpectedly; previous session preserved")
            return Result.model_validate(json.loads(stdout)).model_dump()
    except subprocess.TimeoutExpired:
        raise Error("login_timeout", "Local login dialog timed out; previous session preserved") from None
    except Error:
        raise
    except Exception:
        raise Error("login_ui_unavailable", "Native login chooser unavailable; previous session preserved") from None
    finally:
        if process is not None:
            _stop_dialog(process)


def dialog(tenant_id, ready_file=None):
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
    root.geometry("600x460")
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
    def visible():
        root.update_idletasks()
        root.minsize(600, root.winfo_reqheight())
        show_dialog(root)
        root.update_idletasks()
        if root.winfo_viewable():
            stage("waiting_for_input")
            if ready_file is not None:
                Path(ready_file).write_text("ready", encoding="ascii")
    # Signal readiness only after both login options have been laid out and mapped.
    root.after_idle(visible)
    root.protocol("WM_DELETE_WINDOW", cancel)
    root.after(310000, cancel)
    poll()
    root.mainloop()
    stage("closed")
    return result


def show_dialog(root):
    root.deiconify()
    root.lift()
    root.attributes("-topmost",True)
    root.after(1000,lambda:root.attributes("-topmost",False))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("tenant_id")
    parser.add_argument("--ready-file")
    args = parser.parse_args()
    try:
        print(json.dumps(dialog(args.tenant_id, args.ready_file)))
    except Exception:
        print(Result(operation="login", status="error", error={"code": "login_ui_unavailable", "message": "Python Tk native UI is unavailable"}).model_dump_json())

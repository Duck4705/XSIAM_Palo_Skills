from pathlib import Path
from types import SimpleNamespace
import threading

import anyio
from filelock import FileLock
import pytest

from xsiam.errors import Error
from xsiam import login_ui
from xsiam.models import Result
from xsiam.mcp_server import create_server


def test_launcher_waits_for_visible_chooser_and_keeps_credentials_out_of_args(monkeypatch):
    captured = {}

    class Process:
        returncode = None
        pid = 123

        def __init__(self, args, **kwargs):
            captured.update(args=args, options=kwargs)
            Path(args[-1]).write_text("ready")

        def poll(self):
            return self.returncode

        def communicate(self, timeout):
            self.returncode = 0
            return Result(operation="login", tenant_id="alpha", status="error",
                          error={"code": "login_cancelled"}).model_dump_json(), ""

    monkeypatch.setattr(login_ui.subprocess, "Popen", Process)
    result = login_ui._launch_dialog("alpha")
    assert result["error"]["code"] == "login_cancelled"
    assert captured["args"][1:5] == ["-m", "xsiam.login_ui", "alpha", "--ready-file"]
    assert captured["options"]["stdin"] == login_ui.subprocess.DEVNULL
    if login_ui.os.name == "nt":
        assert captured["options"]["startupinfo"].lpDesktop == "winsta0\\default"


def test_invisible_chooser_fails_promptly_and_cleans_up_child(monkeypatch):
    process = SimpleNamespace(poll=lambda: None)
    monkeypatch.setattr(login_ui.subprocess, "Popen", lambda *a, **kw: process)
    ticks = iter([0, 16])
    monkeypatch.setattr(login_ui.time, "monotonic", lambda: next(ticks))
    cleaned = []
    monkeypatch.setattr(login_ui, "_stop_dialog", cleaned.append)
    with pytest.raises(Error) as error:
        login_ui._launch_dialog("alpha")
    assert error.value.code == "login_ui_unavailable"
    assert cleaned == [process]


def test_duplicate_login_is_rejected_without_opening_second_window(store, monkeypatch):
    monkeypatch.setattr(login_ui, "Store", lambda: store)
    monkeypatch.setattr(login_ui, "_launch_dialog", lambda _: pytest.fail("Duplicate window"))
    with FileLock(str(store.root / "login-alpha.lock"), timeout=0):
        with pytest.raises(Error) as error:
            login_ui.launch("alpha")
    assert error.value.code == "login_in_progress"


def test_windows_timeout_stops_entire_venv_process_tree(monkeypatch):
    monkeypatch.setattr(login_ui, "os", SimpleNamespace(name="nt"))
    captured = []
    monkeypatch.setattr(login_ui.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(login_ui.subprocess, "run", lambda args, **kw: captured.append(args))
    process = SimpleNamespace(pid=123, poll=lambda: None,
                              communicate=lambda **kw: ("", ""))
    login_ui._stop_dialog(process)
    assert captured == [["taskkill", "/PID", "123", "/T", "/F"]]


async def test_pending_mfa_does_not_block_mcp_status():
    started, finish = threading.Event(), threading.Event()

    class Client:
        def call(self, operation, **kwargs):
            if operation == "login":
                started.set()
                assert finish.wait(5), "MCP event loop blocked while waiting for MFA"
            return Result(operation=operation, tenant_id="alpha").model_dump()

    server = create_server(Client())

    async def login():
        result = await server.call_tool("XSIAM_login", {"tenant_id": "alpha"})
        assert result[1]["operation"] == "login"

    try:
        with anyio.fail_after(8):
            async with anyio.create_task_group() as group:
                group.start_soon(login)
                while not started.is_set():
                    await anyio.sleep(0.01)
                result = await server.call_tool("XSIAM_status", {"tenant_id": "alpha"})
                assert result[1]["operation"] == "status"
                finish.set()
    finally:
        finish.set()

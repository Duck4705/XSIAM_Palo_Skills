import json
import os
import subprocess
import sys
from pathlib import Path
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from xsiam.tool_specs import SPECS


def test_cli_issue_exclusions_accept_json_arrays(monkeypatch, capsys):
    from xsiam import cli as module
    from xsiam.models import Result
    captured = {}
    class Client:
        def call(self, operation, **kwargs):
            captured.update(kwargs)
            return Result(operation=operation).model_dump()
    monkeypatch.setattr(module, "XSIAMClient", Client)
    assert module.main(["list-issues", "--tenant", "alpha",
                        "--exclude-categories", '["IP"]',
                        "--exclude-detection-methods", '["PAN NGFW","Vulnerability Policy"]',
                        "--exclude-statuses", '["Resolved"]']) == 0
    assert captured["exclude_categories"] == ["IP"]
    assert captured["exclude_detection_methods"] == ["PAN NGFW", "Vulnerability Policy"]
    assert captured["exclude_statuses"] == ["Resolved"]
    assert json.loads(capsys.readouterr().out)["status"] == "success"


def cli(tmp_path, *args):
    env = {**os.environ, "XSIAM_HOME": str(tmp_path)}
    exe = Path(sys.executable).parent / ("xsiam.exe" if os.name == "nt" else "xsiam")
    return subprocess.run([str(exe), *args], capture_output=True, text=True, env=env, timeout=20)


def test_real_cli_entrypoint(tmp_path):
    assert cli(tmp_path,"--help").returncode==0
    assert cli(tmp_path,"--version").stdout.strip()=="1.0.0"
    result=cli(tmp_path,"register-tenant","--tenant","sample","--console-url","https://console.example.com")
    assert result.returncode==0,result.stderr+result.stdout
    second=cli(tmp_path,"list-tenants")
    assert json.loads(second.stdout)["rows"][0]["tenant_id"]=="sample"
    bad=cli(tmp_path,"list-issues","--tenant","missing","--limit","1001")
    assert bad.returncode==1 and json.loads(bad.stdout)["error"]["code"]=="invalid_input"


async def test_real_mcp_stdio_entrypoint(tmp_path):
    exe=Path(sys.executable).parent/("xsiam-mcp.exe" if os.name=="nt" else "xsiam-mcp")
    params=StdioServerParameters(command=str(exe),env={**os.environ,"XSIAM_HOME":str(tmp_path)})
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            init=await session.initialize()
            assert init.serverInfo.name=="XSIAM_Palo_Skills"
            listing=await session.list_tools()
            names={t.name for t in listing.tools}
            assert names=={"XSIAM_"+op for op in SPECS}
            assert all(t.outputSchema for t in listing.tools)
            assert all(t.inputSchema.get("additionalProperties") is False for t in listing.tools)
            by_name = {tool.name: tool for tool in listing.tools}
            assert by_name["XSIAM_list_datasets"].annotations.readOnlyHint is False
            assert by_name["XSIAM_get_dataset_schema"].annotations.readOnlyHint is True
            registered=await session.call_tool("XSIAM_register_tenant",{"tenant_id":"sample","console_url":"https://console.example.com"})
            assert not registered.isError,str(registered)
            output=json.loads(registered.content[0].text)
            assert output["status"]=="success",output
            invalid=await session.call_tool("XSIAM_search_xql",{"tenant_id":"sample","query":"dataset=sample","limit":1001})
            assert invalid.isError
            extra=await session.call_tool("XSIAM_status",{"tenant_id":"sample","api_key":"must-not-echo"})
            assert extra.isError
            assert "must-not-echo" not in str(extra)
    # A completely new STDIO process sees the persisted profile.
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            result=await session.call_tool("XSIAM_list_tenants",{})
            assert json.loads(result.content[0].text)["rows"][0]["tenant_id"]=="sample"

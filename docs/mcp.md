# MCP setup and Agent Skill

Install the Python package first. Activate its environment so the entrypoints resolve, or supply the absolute entrypoint path appropriate to your machine. No developer machine paths or secrets are bundled.

## Codex

```bash
codex mcp add XSIAM_Palo_Skills -- xsiam-mcp
codex mcp list
```

Equivalent `~/.codex/config.toml`:

```toml
[mcp_servers.XSIAM_Palo_Skills]
command = "xsiam-mcp"
startup_timeout_sec = 20
tool_timeout_sec = 360
```

Copy the entire `skills/xsiam-palo` folder to project `.agents/skills/xsiam-palo` or user `~/.agents/skills/xsiam-palo`. Invoke `$xsiam-palo`. openai.yaml declares the named MCP dependency without inventing a remote URL for a local STDIO server.

## Claude Code

```bash
claude mcp add --transport stdio XSIAM_Palo_Skills -- xsiam-mcp
claude mcp list
```

Equivalent project `.mcp.json`:

```json
{"mcpServers":{"XSIAM_Palo_Skills":{"type":"stdio","command":"xsiam-mcp","args":[]}}}
```

Copy Skill directory to `.claude/skills/xsiam-palo` or `~/.claude/skills/xsiam-palo`. Invoke `/xsiam-palo`. Configure MCP tool-call timeout at least 330 seconds for interactive login. Review project MCP approval when Claude Code requests it.

## Other clients

Use STDIO process command `xsiam-mcp` with no secret arguments. MCP Python SDK ClientSession + stdio_client is tested in `tests/test_cli_mcp.py`. Server discovery supplies flat typed input schemas and Result output schemas. Local registration/login/logout carry side effects. XQL submit/hunt create jobs and consume quota; annotations are conservative and never enforce security.

STDOUT is reserved for MCP protocol; diagnostics go to STDERR. No network MCP transport is enabled. Skill installation does not install/start the MCP server.

Sources reviewed 2026-11-29: [Codex MCP](https://developers.openai.com/codex/mcp), [Codex Skills](https://developers.openai.com/codex/skills), [Claude MCP](https://code.claude.com/docs/en/mcp), [Claude skills](https://code.claude.com/docs/en/skills), [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk), [MCP tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools), [Agent Skills](https://agentskills.io/specification).

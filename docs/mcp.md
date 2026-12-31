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

### Project-local configuration and reload

For a trusted project, put this table in `.codex/config.toml`, replacing the paths with this checkout's absolute paths:

```toml
[mcp_servers.XSIAM_Palo_Skills]
command = 'C:/path/to/project/.venv/Scripts/python.exe'
args = ["-m", "xsiam.mcp_server"]
cwd = 'C:/path/to/project'
enabled = true
startup_timeout_sec = 20
tool_timeout_sec = 360
```

This checkout's machine-specific `.codex/config.toml` is ignored by Git. It overrides the same named server's project settings without modifying unrelated user-level servers. Project `.codex/` configuration is loaded only for trusted projects; do not lower security settings to make it load. Keep secrets out of the config. The `cwd` and Python executable must point to the same checkout; update both if moving the project.

Validate from the repository directory with `codex mcp get XSIAM_Palo_Skills --json`. This confirms effective configuration, not that an existing desktop connection restarted. `codex mcp add/remove` edits registration; it does not prove a running Python process imported new code. The currently installed CLI has no `codex mcp restart` command.

After code/config changes, use the desktop client's MCP server Restart control when available; otherwise reconnect/reopen the client session. Verify a fresh MCP initialization discovers 21 `XSIAM_*` tools and call `XSIAM_list_tenants`/`XSIAM_status` directly. Never report reload success from config validation or a separate smoke-test process alone. `XSIAM_login` authenticates to XSIAM; `codex mcp login` is an MCP OAuth command and does not replace this server's native XSIAM chooser.

Guide and example prompts: [AI guide](ai-guide.md). Official configuration behavior: [Codex config basics](https://learn.chatgpt.com/docs/config-file/config-basic), [MCP connection and restart](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) (reviewed 2026-12-12).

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

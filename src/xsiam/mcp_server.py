"""Thin FastMCP STDIO adapter over shared core."""
import inspect
from functools import partial
import anyio
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations, CallToolResult, TextContent
from pydantic import ValidationError
from .client import XSIAMClient
from .models import Result
from .tool_specs import SPECS


class StrictFastMCP(FastMCP):
    """Reject unknown inputs before SDK parsing; never echo validation inputs."""
    async def list_tools(self):
        tools = await super().list_tools()
        for tool in tools:
            operation = tool.name.removeprefix("XSIAM_")
            tool.inputSchema = SPECS[operation][0].model_json_schema()
        return tools

    async def call_tool(self, name, arguments):
        operation = name.removeprefix("XSIAM_")
        try:
            if not name.startswith("XSIAM_") or operation not in SPECS:
                raise ValueError()
            SPECS[operation][0].model_validate(arguments)
        except (ValidationError, ValueError, TypeError):
            result = Result(operation="input_validation", status="error", error={"code": "invalid_input", "message": "Tool arguments do not match the declared schema"})
            return CallToolResult(content=[TextContent(type="text", text=result.model_dump_json())], structuredContent=result.model_dump(), isError=True)
        try:
            return await super().call_tool(name, arguments)
        except Exception:
            result = Result(operation=operation, status="error", error={"code": "internal_error", "message": "Tool execution failed; sensitive details withheld"})
            return CallToolResult(content=[TextContent(type="text", text=result.model_dump_json())], structuredContent=result.model_dump(), isError=True)


def create_server(client=None):
    server = StrictFastMCP("XSIAM_Palo_Skills")
    client = client or XSIAMClient()
    for operation, (model, description) in SPECS.items():
        def make_callable(op, input_model):
            def execute(kwargs):
                validated = input_model.model_validate(kwargs)
                return Result.model_validate(client.call(op, **validated.model_dump(exclude_none=True)))
            if op == "login":
                async def call(**kwargs) -> Result:
                    # Keep status and other MCP requests responsive during manual MFA.
                    return await anyio.to_thread.run_sync(partial(execute, kwargs))
            else:
                def call(**kwargs) -> Result:
                    return execute(kwargs)
            params = []
            annotations = {"return": Result}
            for name, field in input_model.model_fields.items():
                annotation = field.annotation
                # Preserve bounds/descriptions in JSON Schema through Annotated Field.
                from typing import Annotated
                annotation = Annotated[annotation, field]
                annotations[name] = annotation
                params.append(inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, default=inspect.Parameter.empty if field.is_required() else field.default, annotation=annotation))
            call.__signature__ = inspect.Signature(params, return_annotation=Result)
            call.__annotations__ = annotations
            call.__name__ = "XSIAM_" + op
            return call
        # Dataset access probes can also create XQL jobs and consume quota.
        local_mutation = operation in {"register_tenant", "login", "logout", "search_xql", "hunt_ioc", "list_datasets"}
        server.add_tool(make_callable(operation, model), name="XSIAM_" + operation,
                        description=description, annotations=ToolAnnotations(readOnlyHint=not local_mutation, destructiveHint=False, openWorldHint=operation not in {"list_tenants", "status", "register_tenant", "logout", "check_xql", "get_dataset_schema"}))
    return server


def main():
    import logging
    logging.getLogger("httpx").setLevel(logging.WARNING)
    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()

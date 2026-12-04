"""Maintainer utility: extract only reviewed read routes from official API pages.

Input files are downloaded to the OS temporary directory, never tenant traffic.
See docs/api-reference.md for original sources and review date.
"""
import json
import re
import tempfile
from pathlib import Path

SELECTED = {
    "/public_api/v1/issue/search": "issues",
    "/public_api/v1/case/search": "cases",
    "/public_api/v1/case/artifacts/{case-id}/": "case_artifacts",
    "/public_api/v1/case/timeline/{case-id}/": "case_timeline",
    "/public_api/v1/assets": "assets",
    "/public_api/v1/assets/{id}": "asset",
    "/public_api/v1/endpoints/get_endpoints": "endpoints",
    "/public_api/v1/endpoints/get_endpoint": "endpoint",
    "/public_api/v1/xql/get_datasets": "datasets",
    "/public_api/v1/indicators/get": "indicators",
    "/public_api/v1/xql/start_xql_query": "xql_start",
    "/public_api/v1/xql/get_query_results": "xql_results",
    "/public_api/v1/xql/get_quota": "quota",
}


def main():
    contracts = {}
    for path in Path(tempfile.gettempdir()).glob("*.md"):
        content = path.read_text(encoding="utf-8")
        for block in re.findall(r"```json\s*([\s\S]*?)```", content):
            try:
                spec = json.loads(block)
            except ValueError:
                continue
            for route, methods in spec.get("paths", {}).items():
                for method, op in methods.items():
                    print(method, route)
                    if route not in SELECTED or method not in {"get", "post"}:
                        continue
                    contracts[SELECTED[route]] = {
                        "route": route, "method": method.upper(),
                        "source": "https://cortex-docs.paloaltonetworks.com/xsiam-api/" + path.stem[4:].replace("cortex-platform-", "cortex-platform/").replace("issues-apis-", "issues-apis/").replace("cases-apis-", "cases-apis/"),
                        "version": spec["info"]["version"], "reviewed_at": "2026-11-29",
                        "request": op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {"type": "object", "maxProperties": 0}),
                        "response": op["responses"]["200"].get("content", {}).get("application/json", {}).get("schema", {}),
                        "components": spec.get("components", {}),
                    }
    # Retain the technical schema, not copied narrative manuals/examples.
    def compact(value):
        if isinstance(value, dict):
            return {k: compact(v) for k, v in value.items() if k not in {"description", "title", "example", "examples", "externalDocs"}}
        if isinstance(value, list):
            return [compact(v) for v in value]
        return value
    contracts = compact(contracts)
    target = Path(__file__).resolve().parents[1] / "src/xsiam/contracts.json"
    target.write_text(json.dumps(contracts, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

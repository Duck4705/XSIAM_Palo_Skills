import argparse
import json
import re
import sys
from pathlib import Path
from pydantic import ValidationError
from . import __version__
from .client import XSIAMClient
from .errors import Error
from .models import Result, now
from .tool_specs import SPECS

ALIASES = {"query": "search_xql", "get-case": "get_case_details", "get-issue": "get_issue_details"}


def import_schema(client, tenant, path):
    client.store.tenant(tenant)
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if set(data) - {"dataset", "fields", "ioc_fields", "source", "verified_at", "time_field"}:
        raise Error("invalid_input", "Unknown schema metadata property")
    name = data["dataset"]
    valid = lambda v: isinstance(v, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", v)
    if not valid(name) or not data.get("fields") or not data.get("source") or not data.get("verified_at"):
        raise Error("invalid_input", "Dataset, fields, evidence source and verified_at are required")
    if not isinstance(data["fields"], dict) or any(not valid(f) or not isinstance(t, str) for f, t in data["fields"].items()):
        raise Error("invalid_input", "Fields must map safe field names to documented data types")
    if data.get("time_field") not in data["fields"]:
        raise Error("invalid_input", "A verified time_field is required")
    for kind, fields in data.get("ioc_fields", {}).items():
        if kind not in {"ipv4", "ipv6", "domain", "url", "md5", "sha1", "sha256"} or not isinstance(fields, list) or any(f not in data["fields"] for f in fields):
            raise Error("invalid_input", "IOC mappings must reference verified fields")
    client.store.put("metadata", tenant, name, data)
    return Result(operation="import_schema", tenant_id=tenant, capability_status="user_verified_metadata", data={"dataset": name}).model_dump()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="xsiam", description="XSIAM_Palo_Skills - read-only CLI, JSON output")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    for op, (model, description) in SPECS.items():
        name = op.replace("_", "-")
        aliases = [a for a, target in ALIASES.items() if target == op]
        command = sub.add_parser(name, aliases=aliases, help=description)
        command.set_defaults(operation=op)
        for field_name, field in model.model_fields.items():
            flag = "--tenant" if field_name == "tenant_id" else "--" + field_name.replace("_", "-")
            kwargs = {"dest": field_name, "required": field.is_required(), "default": None}
            if field_name in {"limit", "offset", "timeout_seconds", "case_id", "access_check_limit", "access_timeout_seconds"}:
                kwargs["type"] = int
            if field_name=="check_access":
                kwargs["action"]="store_true"
            if field_name in {"dataset_names", "exclude_categories", "exclude_detection_methods", "exclude_statuses"}:
                kwargs["type"]=json.loads
                kwargs["help"]='JSON array of exact values'
            if field_name == "iocs":
                kwargs["type"] = json.loads
                kwargs["help"] = 'JSON list, e.g. [{"type":"ipv4","value":"203.0.113.10"}]'
            command.add_argument(flag, **kwargs)
        if op == "hunt_ioc":
            # Convenience single IOC alternative; type is explicit to avoid ambiguous hashes/domains.
            for action in command._actions:
                if action.dest == "iocs":
                    action.required = False
            command.add_argument("--ioc")
            command.add_argument("--ioc-type", default="ipv4")
    schema = sub.add_parser("import-schema", help="Import tenant-verified dataset fields from a local JSON file")
    schema.add_argument("--tenant", required=True)
    schema.add_argument("--file", required=True)
    args = vars(parser.parse_args(argv))
    command = args.pop("command")
    try:
        client = XSIAMClient()
        if command == "import-schema":
            result = import_schema(client, args["tenant"], args["file"])
        else:
            operation = args.pop("operation")
            if operation == "hunt_ioc":
                ioc = args.pop("ioc")
                kind = args.pop("ioc_type")
                if ioc:
                    args["iocs"] = [{"type": kind, "value": ioc}]
            model = SPECS[operation][0]
            validated = model.model_validate({k: v for k, v in args.items() if v is not None})
            result = client.call(operation, **validated.model_dump(exclude_none=True))
    except (ValueError, KeyError, OSError, ValidationError, Error) as exc:
        result = Result(operation=command, status="error", error={"code": exc.code if isinstance(exc, Error) else "invalid_input", "message": exc.message if isinstance(exc, Error) else "Invalid input or local configuration"}).model_dump()
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["status"] in {"success", "query_pending"} else 1


if __name__ == "__main__":
    sys.exit(main())

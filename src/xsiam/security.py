import re
from urllib.parse import urlsplit
from .errors import Error


def origin(url: str, allow_path=False):
    if not isinstance(url, str) or re.search(r"[\s\\%]", url):
        raise Error("invalid_input", "Invalid HTTPS URL")
    try:
        u = urlsplit(url)
        port = u.port
    except ValueError:
        raise Error("invalid_input", "Invalid HTTPS URL") from None
    if (u.scheme != "https" or not u.hostname or u.username or u.password or u.query or u.fragment
            or (not allow_path and u.path not in {"", "/"}) or ".." in u.path):
        raise Error("invalid_input", "An explicit HTTPS origin without credentials is required")
    host = u.hostname.encode("idna").decode("ascii")
    if ":" in host:
        host = f"[{host}]"
    return f"https://{host}" + (f":{port}" if port and port != 443 else "")


def identifier(value):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", str(value)):
        raise Error("invalid_input", "Invalid identifier")
    return str(value)


SENSITIVE = re.compile(r"password|authorization|cookie|token|secret|api.?key|nonce|signature|storage.?state", re.I)


def redact(value, secrets=()):
    if isinstance(value, dict):
        return {k: "[REDACTED]" if SENSITIVE.search(k) else redact(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v, secrets) for v in value]
    if isinstance(value, str):
        for secret in secrets:
            if secret:
                value = value.replace(secret, "[REDACTED]")
        value = re.sub(r"(?i)(bearer\s+)[\w.=-]+", r"\1[REDACTED]", value)
        value = re.sub(r"(?i)((?:password|api_key|authorization|cookie|token)\s*[=:]\s*)[^\s,;]+", r"\1[REDACTED]", value)
    return value

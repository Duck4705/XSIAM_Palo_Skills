import hashlib
import secrets
import string
import time
from .errors import Error


def headers(key_id, key, mode, *, timestamp=None, nonce=None):
    if not key_id or not key or any(c in key_id + key for c in "\r\n"):
        raise Error("invalid_credentials", "Invalid API credential format")
    result = {"x-xdr-auth-id": key_id, "Authorization": key}
    if mode == "advanced":
        nonce = nonce or "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(64))
        timestamp = str(timestamp if timestamp is not None else int(time.time()) * 1000)
        result.update({"x-xdr-nonce": nonce, "x-xdr-timestamp": timestamp,
                       "Authorization": hashlib.sha256((key + nonce + timestamp).encode("utf-8")).hexdigest()})
    elif mode != "standard":
        raise Error("invalid_input", "Select standard or advanced explicitly")
    return result

from typing import Protocol
from .models import now
from .errors import Error
from .transport import CONTRACTS, Transport


class Adapter(Protocol):
    def read(self, operation: str, body: dict | None = None, **kwargs): ...


class PublicApiAdapter:
    name = "public_api"
    def __init__(self, store, tenant, credential=None, http_transport=None):
        self.store, self.tenant = store, tenant
        self.transport = Transport(store, tenant, credential, http_transport)

    def read(self, operation, body=None, **kwargs):
        data = self.transport.request(operation, body, **kwargs)
        self.store.put("capabilities", self.tenant, operation, {"status": "verified", "verified_at": now(), "adapter": "public_api", "source": CONTRACTS[operation]["source"]})
        return data


class WebSessionAdapter:
    name = "web_session"
    """Fail closed until tenant-specific read routes have been reviewed live.

    A browser page or an SSO redirect is not authentication evidence.
    No route discovery, raw fetch or JavaScript execution is exposed to agents.
    """
    def __init__(self, store=None, tenant=None, http_transport=None):
        self.store, self.tenant, self.http_transport = store, tenant, http_transport

    def read(self, operation, body=None, **kwargs):
        if not self.store or not self.tenant:
            raise Error("unsupported_capability", "A tenant-bound encrypted Web session is required")
        from .web_session import WebReadClient
        return WebReadClient(self.store, self.tenant, self.http_transport).read(operation, body, **kwargs)

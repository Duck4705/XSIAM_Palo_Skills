"""Transactional metadata plus encrypted per-tenant secrets, key in OS vault."""
import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
import keyring
from cryptography.fernet import Fernet, InvalidToken
from filelock import FileLock
from .config import storage_root
from .errors import Error


class Store:
    def __init__(self, root=None, vault=None):
        self.root = root or storage_root()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.vault = vault or keyring
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS tenants(id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS secrets(tenant TEXT, adapter TEXT, data BLOB, expires REAL, PRIMARY KEY(tenant,adapter));
                CREATE TABLE IF NOT EXISTS queries(tenant TEXT, id TEXT, data TEXT, PRIMARY KEY(tenant,id));
                CREATE TABLE IF NOT EXISTS capabilities(tenant TEXT, operation TEXT, data TEXT, PRIMARY KEY(tenant,operation));
                CREATE TABLE IF NOT EXISTS metadata(tenant TEXT, dataset TEXT, data TEXT, PRIMARY KEY(tenant,dataset));
            """)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.root / "state.sqlite3", timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def cipher(self):
        try:
            backend = self.vault.get_keyring() if hasattr(self.vault, "get_keyring") else self.vault
            module = type(backend).__module__
            if self.vault is keyring and not module.startswith(("keyring.backends.Windows", "keyring.backends.macOS", "keyring.backends.SecretService")):
                raise ValueError("Unsupported credential backend")
            # A random store identity avoids collisions between independent installations.
            with FileLock(str(self.root / "identity.lock"), timeout=10):
                path = self.root / "identity"
                if not path.exists():
                    path.write_text(str(uuid.uuid4()), encoding="ascii")
                account = path.read_text(encoding="ascii")
                key = self.vault.get_password("XSIAM_Palo_Skills", account)
                if not key:
                    key = Fernet.generate_key().decode()
                    self.vault.set_password("XSIAM_Palo_Skills", account, key)
                return Fernet(key.encode())
        except Exception:
            raise Error("credential_store_unavailable", "A supported OS credential store is required; no plaintext fallback") from None

    def put_tenant(self, tenant):
        with self.db() as db:
            if db.execute("SELECT 1 FROM tenants WHERE id=?", (tenant.tenant_id,)).fetchone():
                raise Error("invalid_input", "Tenant already registered; destination changes require a new profile")
            db.execute("INSERT INTO tenants VALUES(?,?)", (tenant.tenant_id, tenant.model_dump_json()))

    def tenant(self, tenant_id):
        with self.db() as db:
            row = db.execute("SELECT data FROM tenants WHERE id=?", (tenant_id,)).fetchone()
        if not row:
            raise Error("tenant_not_found", "Register this exact tenant ID first")
        return json.loads(row[0])

    def tenants(self):
        with self.db() as db:
            return [json.loads(r[0]) for r in db.execute("SELECT data FROM tenants ORDER BY id")]

    def save_secret(self, tenant, adapter, data, ttl=28800):
        self.tenant(tenant)
        payload = self.cipher().encrypt(json.dumps({"tenant_id": tenant, "adapter": adapter, **data}).encode())
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO secrets VALUES(?,?,?,?)", (tenant, adapter, payload, time.time() + ttl))
            if adapter=="web_session":
                db.execute("DELETE FROM capabilities WHERE tenant=? AND operation='web_health' AND json_extract(data,'$.status')='session_expired'",(tenant,))

    def secret(self, tenant, adapter):
        with self.db() as db:
            row = db.execute("SELECT data,expires FROM secrets WHERE tenant=? AND adapter=?", (tenant, adapter)).fetchone()
        if not row:
            raise Error("login_required", "Use explicit interactive login")
        if row[1] <= time.time():
            raise Error("session_expired", "Local session expired; log in explicitly")
        try:
            data = json.loads(self.cipher().decrypt(row[0]))
        except (InvalidToken, ValueError):
            raise Error("credential_store_unavailable", "Encrypted session cannot be decrypted") from None
        if data.get("tenant_id") != tenant or data.get("adapter") != adapter:
            raise Error("tenant_mismatch", "Session binding mismatch")
        return data

    def logout(self, tenant):
        self.tenant(tenant)
        with self.db() as db:
            for table in ("secrets", "queries", "capabilities"):
                db.execute(f"DELETE FROM {table} WHERE tenant=?", (tenant,))

    def refresh_secret(self,tenant,adapter,data):
        """Refresh cookies without extending the existing local session expiry."""
        if data.get("tenant_id")!=tenant or data.get("adapter")!=adapter:
            raise Error("tenant_mismatch","Session refresh binding mismatch")
        payload=self.cipher().encrypt(json.dumps(data).encode())
        with self.db() as db:
            db.execute("UPDATE secrets SET data=? WHERE tenant=? AND adapter=? AND expires>?",(payload,tenant,adapter,time.time()))

    def put(self, table, tenant, key, data):
        if table not in {"queries", "capabilities", "metadata"}:
            raise ValueError("Unknown local table")
        with self.db() as db:
            db.execute(f"INSERT OR REPLACE INTO {table} VALUES(?,?,?)", (tenant, key, json.dumps(data)))

    def get(self, table, tenant, key):
        column = {"queries": "id", "capabilities": "operation", "metadata": "dataset"}[table]
        with self.db() as db:
            row = db.execute(f"SELECT data FROM {table} WHERE tenant=? AND {column}=?", (tenant, key)).fetchone()
        return json.loads(row[0]) if row else None

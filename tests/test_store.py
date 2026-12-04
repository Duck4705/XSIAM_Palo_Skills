import concurrent.futures
import sqlite3
import pytest
from xsiam.errors import Error
from xsiam.store import Store


def test_encrypted_and_process_persistent(store):
    assert b"synthetic-secret" not in (store.root / "state.sqlite3").read_bytes()
    other = Store(store.root, store.vault)
    assert other.secret("alpha", "public_api")["key"] == "synthetic-secret"


def test_concurrent_atomic_updates(store):
    def update(i):
        store.put("queries", "alpha", str(i), {"counter": i})
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(update, range(20)))
    assert all(store.get("queries", "alpha", str(i)) == {"counter": i} for i in range(20))


def test_expiry_and_logout_isolation(store):
    store.save_secret("alpha", "public_api", {"key": "x"}, ttl=-1)
    with pytest.raises(Error) as error:
        store.secret("alpha", "public_api")
    assert error.value.code == "session_expired"
    store.logout("alpha")
    assert store.secret("beta", "public_api")["key"] == "synthetic-secret"


def test_vault_failure_never_plaintext(store):
    store.vault.get_password = lambda *a: (_ for _ in ()).throw(RuntimeError("secret-message"))
    with pytest.raises(Error) as error:
        store.save_secret("alpha", "public_api", {"key": "must-not-leak"})
    assert error.value.code == "credential_store_unavailable"
    assert "must-not-leak" not in str(error.value)


def test_encrypted_binding_cannot_swap_tenant(store):
    with store.db() as db:
        blob = db.execute("SELECT data FROM secrets WHERE tenant='alpha'").fetchone()[0]
        db.execute("UPDATE secrets SET data=? WHERE tenant='beta'", (blob,))
    with pytest.raises(Error) as error:
        store.secret("beta", "public_api")
    assert error.value.code == "tenant_mismatch"

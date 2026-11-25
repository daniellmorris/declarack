"""The same authentication storage contract on SQLite and disposable PostgreSQL."""

import os
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch

from sqlalchemy import delete, select, update

from backend.auth.store import Accounts, token_hash
from backend.errors import OperationError
from backend.storage import Storage
from backend.storage.schema import metadata, sessions, users
from backend.storage.transfer import transfer

PASSWORD = "fixture-administrator-password"


class AccountContract(unittest.TestCase):
    url = None

    def test_permission_workflow_lock_is_exclusive_and_released(self):
        from backend.storage.locks import advisory_lock

        with advisory_lock(self.storage, "authorization-policy"):
            with self.assertRaises(OperationError) as error:
                with advisory_lock(self.storage, "authorization-policy"):
                    self.fail("Concurrent lock admission")
            self.assertEqual(error.exception.status, 409)
        with advisory_lock(self.storage, "authorization-policy"):
            pass

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.storage = Storage(self.root, self.url)
        self.addCleanup(self.storage.engine.dispose)
        with self.storage.transaction() as db:
            for table in reversed(metadata.sorted_tables):
                db.execute(delete(table))
        self.accounts = Accounts(self.storage)
        self.accounts.bootstrap(lambda: ("Admin", PASSWORD))
        self.admin = self.accounts.list()[0]
        token = self.accounts.login("admin", PASSWORD, "127.0.0.1")["token"]
        self.principal = {"id": self.admin["id"], "session_hash": token_hash(token)}

    def test_bootstrap_is_one_time_and_never_stores_raw_password_or_session_token(self):
        self.assertFalse(
            self.accounts.bootstrap(
                lambda: self.fail("Must not reread bootstrap secrets")
            )
        )
        with self.storage.engine.connect() as db:
            row = db.execute(select(users)).mappings().one()
            self.assertNotIn(PASSWORD, row["password_hash"])
            self.assertTrue(row["password_hash"].startswith("scrypt:32768:8:3$"))
        login = self.accounts.login("ADMIN", PASSWORD, "127.0.0.1")
        self.assertEqual(
            self.accounts.session(login["token"])["user"]["username"], "admin"
        )
        with self.storage.engine.connect() as db:
            stored = (
                db.execute(
                    select(sessions).where(
                        sessions.c.token_hash == token_hash(login["token"])
                    )
                )
                .mappings()
                .one()
            )
            self.assertEqual(stored["token_hash"], token_hash(login["token"]))
            self.assertNotEqual(stored["token_hash"], login["token"])
        self.assertNotIn("password_hash", login["user"])

    def test_disable_reset_and_revoke_invalidate_sessions_across_instances(self):
        second = Accounts(self.storage)
        person = self.accounts.create("operator", PASSWORD, self.principal)
        token = second.login("operator", PASSWORD, "127.0.0.1")["token"]
        self.accounts.change(
            person["id"], {"password": PASSWORD + "-new"}, self.principal
        )
        self.assertIsNone(second.session(token))
        with self.assertRaisesRegex(OperationError, "Invalid username"):
            second.login("operator", PASSWORD, "127.0.0.1")
        token = second.login("operator", PASSWORD + "-new", "127.0.0.1")["token"]
        self.accounts.change(person["id"], {"disabled": True}, self.principal)
        self.assertIsNone(second.session(token))
        with self.assertRaises(OperationError):
            second.login("operator", PASSWORD + "-new", "127.0.0.1")
        self.accounts.change(person["id"], {"disabled": False}, self.principal)
        token = second.login("operator", PASSWORD + "-new", "127.0.0.1")["token"]
        self.accounts.revoke(person["id"], self.principal)
        self.assertIsNone(second.session(token))

    def test_concurrent_administrators_cannot_disable_each_other_and_leave_no_admin(
        self,
    ):
        other = self.accounts.create("second", PASSWORD, self.principal)

        other_token = self.accounts.login("second", PASSWORD, "127.0.0.1")["token"]
        other_principal = {"id": other["id"], "session_hash": token_hash(other_token)}

        def disable(pair):
            target, actor = pair
            try:
                self.accounts.change(target, {"disabled": True}, actor)
                return True
            except OperationError:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(
                pool.map(
                    disable,
                    [
                        (other["id"], self.principal),
                        (self.admin["id"], other_principal),
                    ],
                )
            )
        self.assertEqual(sum(outcomes), 1)
        self.assertEqual(sum(not row["disabled"] for row in self.accounts.list()), 1)
        survivor = next(row for row in self.accounts.list() if not row["disabled"])
        with self.assertRaisesRegex(OperationError, "own account"):
            self.accounts.change(
                survivor["id"],
                {"disabled": True},
                self.principal
                if survivor["id"] == self.admin["id"]
                else other_principal,
            )

    def test_expiry_logout_and_host_recovery(self):
        token = self.accounts.login("admin", PASSWORD, "127.0.0.1")["token"]
        with self.storage.transaction() as db:
            db.execute(update(sessions).values(expires=time.time() - 1))
        self.assertIsNone(self.accounts.session(token))
        token = self.accounts.login("admin", PASSWORD, "127.0.0.1")["token"]
        self.accounts.logout(token)
        self.assertIsNone(self.accounts.session(token))
        token = self.accounts.login("admin", PASSWORD, "127.0.0.1")["token"]
        self.accounts.recover("admin", PASSWORD + "-recovered")
        self.assertIsNone(self.accounts.session(token))
        self.assertTrue(
            self.accounts.login("admin", PASSWORD + "-recovered", "127.0.0.1")
        )

    def test_shared_throttle_survives_instance_change_and_does_not_enumerate_accounts(
        self,
    ):
        for attempt in range(10):
            with self.assertRaisesRegex(OperationError, "Invalid username or password"):
                self.accounts.login(
                    "admin" if attempt % 2 else "missing", "wrong", "192.0.2.1"
                )
        second = Accounts(self.storage)
        with self.assertRaises(OperationError) as raised:
            second.login("admin", PASSWORD, "192.0.2.1")
        self.assertEqual(raised.exception.status, 429)
        self.assertTrue(second.login("admin", PASSWORD, "192.0.2.2"))

    def test_validation_and_portable_backup_preserve_accounts_and_session_revocation(
        self,
    ):
        for name, secret in [("bad name", PASSWORD), ("short", "tiny")]:
            with self.assertRaises(OperationError):
                self.accounts.create(name, secret, self.principal)
        token = self.accounts.login("admin", PASSWORD, "127.0.0.1")["token"]
        destination = Storage(self.root / "copy")
        self.addCleanup(destination.engine.dispose)
        transfer(self.storage, destination)
        copied = Accounts(destination)
        self.assertEqual(copied.session(token)["user"]["id"], self.admin["id"])
        copied.revoke(self.admin["id"], self.principal)
        self.assertIsNone(copied.session(token))
        self.assertIsNotNone(self.accounts.session(token))

    def test_revoked_in_flight_account_mutation_is_rechecked_under_lock(self):
        person = self.accounts.create("creator", PASSWORD, self.principal)
        token = self.accounts.login("creator", PASSWORD, "127.0.0.1")["token"]
        actor = {"id": person["id"], "session_hash": token_hash(token)}
        started, release = Event(), Event()
        from backend.auth import store

        real_hash = store.generate_password_hash

        def delayed(*args, **kwargs):
            result = real_hash(*args, **kwargs)
            started.set()
            if not release.wait(10):
                raise AssertionError("Timed out waiting for revocation")
            return result

        with ThreadPoolExecutor(max_workers=1) as pool:
            with patch.object(store, "generate_password_hash", side_effect=delayed):
                future = pool.submit(
                    self.accounts.create, "must-not-exist", PASSWORD, actor
                )
                try:
                    self.assertTrue(started.wait(10))
                    self.accounts.revoke(person["id"], self.principal)
                finally:
                    release.set()
                with self.assertRaisesRegex(OperationError, "session"):
                    future.result()
        self.assertNotIn(
            "must-not-exist", [u["username"] for u in self.accounts.list()]
        )

    def test_account_audit_records_identity_and_actions_without_secrets(self):
        person = self.accounts.create("audited", PASSWORD, self.principal)
        self.accounts.change(
            person["id"], {"password": PASSWORD + "-new"}, self.principal
        )
        self.accounts.revoke(person["id"], self.principal)
        events = self.accounts.activity()
        self.assertEqual(events[0]["action"], "sessions.revoked")
        self.assertEqual(events[0]["actor"]["username"], "admin")
        self.assertEqual(events[0]["user_id"], person["id"])
        self.assertNotIn(PASSWORD, str(events))

    def test_role_assignments_survive_restart_and_protect_last_administrator(self):
        from backend.auth.policy import Policy

        policy = Policy(
            {"observer": {"grants": [{"operations": ["system.users.read"]}]}}
        )
        person = self.accounts.create(
            "observer", PASSWORD, self.principal, ["observer"], policy
        )
        self.assertEqual(person["roles"], ["observer"])
        self.assertEqual(person["role"], "user")
        restarted = Accounts(self.storage)
        self.assertEqual(restarted.user(person["id"])["roles"], ["observer"])
        with self.assertRaises(OperationError):
            self.accounts.change(
                self.admin["id"], {"roles": ["observer"]}, self.principal, policy
            )
        self.accounts.change(
            person["id"], {"roles": ["administrator"]}, self.principal, policy
        )
        self.assertEqual(self.accounts.user(person["id"])["role"], "admin")
        self.assertIn(
            "user.roles_changed",
            [event["action"] for event in self.accounts.activity()],
        )

    def test_existing_accounts_migrate_once_and_missing_assignments_fail_closed(self):
        from backend.storage.schema import documents

        with self.storage.transaction() as db:
            db.execute(
                delete(documents).where(documents.c.namespace == "framework.auth.roles")
            )
        migrated = Accounts(self.storage)
        self.assertEqual(migrated.user(self.admin["id"])["roles"], ["administrator"])
        self.storage.documents("framework.auth.roles").delete(self.admin["id"])
        restarted = Accounts(self.storage)
        self.assertEqual(restarted.user(self.admin["id"])["roles"], [])
        restarted.recover("admin", PASSWORD)
        self.assertEqual(restarted.user(self.admin["id"])["roles"], ["administrator"])


@unittest.skipUnless(
    os.environ.get("DECLARACK_TEST_POSTGRES_URL"),
    "Set a disposable PostgreSQL test URL",
)
class PostgreSQLAccounts(AccountContract):
    url = os.environ.get("DECLARACK_TEST_POSTGRES_URL")

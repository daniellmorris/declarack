"""Database-owned administrators and revocable, bounded opaque login sessions."""

import hashlib
import json
import re
import secrets
import time
from uuid import uuid4

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from backend.errors import OperationError
from backend.storage.schema import (
    auth_control,
    documents,
    login_limits,
    sessions,
    users,
)

PASSWORD_METHOD = "scrypt:32768:8:3"
COOKIE = "declarack_session"


def username(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.@-]{0,63}", value
    ):
        raise OperationError(
            "Use a username of 1–64 letters, numbers, dots, underscores, @ or hyphens."
        )
    return value.lower()


def password(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 1024:
        raise OperationError("Passwords must contain 12–1024 characters.")
    return value


def public(row):
    return {key: row[key] for key in ("id", "username", "created", "last_login")} | {
        "role": "admin",
        "disabled": bool(row["disabled"]),
    }


def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def csrf_token(token):
    return token_hash("declarack-csrf:" + token)


class Accounts:
    def __init__(self, storage, session_hours=8):
        if type(session_hours) is not int or not 1 <= session_hours <= 168:
            raise OperationError("Session lifetime must be 1–168 hours.")
        self.storage, self.lifetime = storage, session_hours * 3600
        self.dummy = generate_password_hash(
            secrets.token_urlsafe(32), method=PASSWORD_METHOD
        )

    def lock(self, db):
        # All account writes share one DB row lock; works across processes/replicas.
        if not db.execute(
            select(auth_control.c.id).where(auth_control.c.id == 1)
        ).first():
            try:
                with db.begin_nested():
                    db.execute(insert(auth_control).values(id=1, version=0))
            except IntegrityError:
                pass
        db.execute(
            update(auth_control)
            .where(auth_control.c.id == 1)
            .values(version=auth_control.c.version + 1)
        )

    def bootstrap(self, resolve):
        with self.storage.transaction() as db:
            self.lock(db)
            if db.execute(select(func.count()).select_from(users)).scalar():
                return False
            name, secret = resolve()
            if not secret:
                raise OperationError(
                    "No administrators exist. Set DECLARACK_PASSWORD_FILE, DECLARACK_PASSWORD, or auth.bootstrap_credential."
                )
            created = self._insert(
                db,
                username(name),
                generate_password_hash(password(secret), method=PASSWORD_METHOD),
            )
            self.audit(db, {"type": "bootstrap"}, "user.created", created["id"])
            return True

    def _insert(self, db, name, hashed):
        if db.execute(select(users.c.id).where(users.c.username == name)).first():
            raise OperationError("Username already exists.", 409)
        user_id = uuid4().hex
        db.execute(
            insert(users).values(
                id=user_id,
                username=name,
                password_hash=hashed,
                disabled=0,
                created=time.time(),
            )
        )
        return public(
            db.execute(select(users).where(users.c.id == user_id)).mappings().one()
        )

    @staticmethod
    def actor(db, principal):
        if not isinstance(principal, dict) or set(principal) != {"id", "session_hash"}:
            raise OperationError("Your session is no longer valid.", 401)
        row = (
            db.execute(
                select(users)
                .join(sessions, sessions.c.user_id == users.c.id)
                .where(
                    users.c.id == principal["id"],
                    users.c.disabled == 0,
                    sessions.c.token_hash == principal["session_hash"],
                    sessions.c.expires > time.time(),
                )
            )
            .mappings()
            .first()
        )
        if not row:
            raise OperationError("Your session is no longer valid.", 401)
        return row

    def audit(self, db, actor, action, target):
        self.storage.documents("framework.auth.audit").put_json(
            uuid4().hex,
            {"actor": actor, "action": action, "user_id": target, "at": time.time()},
            connection=db,
        )
        retained = (
            select(documents.c.name)
            .where(documents.c.namespace == "framework.auth.audit")
            .order_by(documents.c.updated.desc())
            .limit(1000)
        )
        db.execute(
            delete(documents).where(
                documents.c.namespace == "framework.auth.audit",
                documents.c.name.not_in(retained),
            )
        )

    def activity(self):
        with self.storage.engine.connect() as db:
            rows = db.execute(
                select(documents.c.content)
                .where(documents.c.namespace == "framework.auth.audit")
                .order_by(documents.c.updated.desc())
                .limit(100)
            )
            return [json.loads(bytes(row.content)) for row in rows]

    @staticmethod
    def identity(row):
        return {"id": row["id"], "username": row["username"], "role": "admin"}

    def list(self):
        with self.storage.engine.connect() as db:
            return [
                public(row)
                for row in db.execute(
                    select(users).order_by(users.c.username)
                ).mappings()
            ]

    def create(self, name, secret, actor):
        name, secret = username(name), password(secret)
        hashed = generate_password_hash(secret, method=PASSWORD_METHOD)
        with self.storage.transaction() as db:
            self.lock(db)
            principal = self.actor(db, actor)
            created = self._insert(db, name, hashed)
            self.audit(db, self.identity(principal), "user.created", created["id"])
            return created

    def change(self, identifier, changes, actor):
        if (
            not isinstance(changes, dict)
            or not changes
            or set(changes) - {"password", "disabled"}
        ):
            raise OperationError("Provide password or disabled settings only.")
        values = {}
        if "password" in changes:
            values["password_hash"] = generate_password_hash(
                password(changes["password"]), method=PASSWORD_METHOD
            )
        if "disabled" in changes:
            if type(changes["disabled"]) is not bool:
                raise OperationError("Disabled must be a boolean.")
            values["disabled"] = int(changes["disabled"])
        with self.storage.transaction() as db:
            self.lock(db)
            principal = self.actor(db, actor)
            row = (
                db.execute(select(users).where(users.c.id == identifier))
                .mappings()
                .first()
            )
            if not row:
                raise OperationError("User not found.", 404)
            if values.get("disabled"):
                if identifier == principal["id"]:
                    raise OperationError("You cannot disable your own account.", 409)
                if (
                    not row["disabled"]
                    and db.execute(
                        select(func.count())
                        .select_from(users)
                        .where(users.c.disabled == 0)
                    ).scalar()
                    <= 1
                ):
                    raise OperationError(
                        "Keep at least one enabled administrator.", 409
                    )
            db.execute(update(users).where(users.c.id == identifier).values(**values))
            if "password_hash" in values or values.get("disabled"):
                db.execute(delete(sessions).where(sessions.c.user_id == identifier))
            for key in changes:
                action = (
                    "user.password_reset"
                    if key == "password"
                    else ("user.disabled" if changes[key] else "user.enabled")
                )
                self.audit(db, self.identity(principal), action, identifier)
            return public(
                db.execute(select(users).where(users.c.id == identifier))
                .mappings()
                .one()
            )

    def revoke(self, identifier, actor):
        with self.storage.transaction() as db:
            self.lock(db)
            principal = self.actor(db, actor)
            if not db.execute(
                select(users.c.id).where(users.c.id == identifier)
            ).first():
                raise OperationError("User not found.", 404)
            db.execute(delete(sessions).where(sessions.c.user_id == identifier))
            self.audit(db, self.identity(principal), "sessions.revoked", identifier)

    def login(self, name, secret, address):
        if (
            not isinstance(name, str)
            or len(name) > 64
            or not isinstance(secret, str)
            or len(secret) > 1024
        ):
            raise OperationError("Invalid username or password.", 401)
        name = name.lower()
        keys = [token_hash("ip:" + (address or "unknown")), token_hash("user:" + name)]
        now = time.time()
        error = None
        with self.storage.transaction() as db:
            self.lock(db)
            db.execute(delete(login_limits).where(login_limits.c.expires <= now))
            db.execute(delete(sessions).where(sessions.c.expires <= now))
            buckets = {
                row["key"]: row
                for row in db.execute(
                    select(login_limits).where(login_limits.c.key.in_(keys))
                ).mappings()
            }
            if any(row["failures"] >= 10 for row in buckets.values()):
                raise OperationError(
                    "Too many login attempts. Try again in five minutes.", 429
                )
            row = (
                db.execute(select(users).where(users.c.username == name))
                .mappings()
                .first()
            )
            valid = check_password_hash(
                row["password_hash"] if row else self.dummy, secret
            )
            if not row or not valid or row["disabled"]:
                for key in keys:
                    if key in buckets:
                        db.execute(
                            update(login_limits)
                            .where(login_limits.c.key == key)
                            .values(failures=login_limits.c.failures + 1)
                        )
                    else:
                        db.execute(
                            insert(login_limits).values(
                                key=key, failures=1, expires=now + 300
                            )
                        )
                error = OperationError("Invalid username or password.", 401)
            else:
                db.execute(delete(login_limits).where(login_limits.c.key.in_(keys)))
                db.execute(
                    update(users).where(users.c.id == row["id"]).values(last_login=now)
                )
                token = secrets.token_urlsafe(32)
                db.execute(
                    insert(sessions).values(
                        token_hash=token_hash(token),
                        user_id=row["id"],
                        created=now,
                        expires=now + self.lifetime,
                    )
                )
                # Keep at most 20 concurrent sessions for each account.
                db.execute(
                    delete(sessions).where(
                        sessions.c.user_id == row["id"],
                        sessions.c.token_hash.not_in(
                            select(sessions.c.token_hash)
                            .where(sessions.c.user_id == row["id"])
                            .order_by(sessions.c.created.desc())
                            .limit(20)
                        ),
                    )
                )
                result = {
                    "user": public({**row, "last_login": now}),
                    "expires_at": now + self.lifetime,
                    "token": token,
                }
        if error:
            raise error
        return result

    def session(self, token):
        if not isinstance(token, str) or not 32 <= len(token) <= 128:
            return None
        with self.storage.engine.connect() as db:
            row = (
                db.execute(
                    select(users, sessions.c.expires)
                    .join(sessions, sessions.c.user_id == users.c.id)
                    .where(
                        sessions.c.token_hash == token_hash(token),
                        sessions.c.expires > time.time(),
                        users.c.disabled == 0,
                    )
                )
                .mappings()
                .first()
            )
        return {"user": public(row), "expires_at": row["expires"]} if row else None

    def logout(self, token):
        with self.storage.transaction() as db:
            db.execute(
                delete(sessions).where(sessions.c.token_hash == token_hash(token))
            )

    def recover(self, name, secret):
        """Host-operator recovery only; deliberately has no HTTP endpoint."""
        name = username(name)
        hashed = generate_password_hash(password(secret), method=PASSWORD_METHOD)
        with self.storage.transaction() as db:
            self.lock(db)
            row = db.execute(select(users.c.id).where(users.c.username == name)).first()
            if not row:
                raise OperationError("User not found.", 404)
            db.execute(
                update(users)
                .where(users.c.id == row.id)
                .values(password_hash=hashed, disabled=0)
            )
            db.execute(delete(sessions).where(sessions.c.user_id == row.id))
            self.audit(db, {"type": "host-operator"}, "user.recovered", row.id)

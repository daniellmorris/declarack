"""Named, hashed, expiring MCP credentials bound to an administrator account."""

import json
import re
import secrets
import time

from sqlalchemy import delete, select

from backend.auth.policy import administrator
from backend.auth.store import public, token_hash
from backend.errors import OperationError
from backend.storage.schema import documents, users

NAMESPACE = "framework.auth.mcp"
SCOPES = ("read", "configure", "activate")
PREFIX = "dcmcp_"


def clear(db, identifier):
    db.execute(
        delete(documents).where(
            documents.c.namespace == NAMESPACE, documents.c.scope == identifier
        )
    )


def actor(accounts, db, principal):
    record = accounts.storage.documents(NAMESPACE, principal["id"]).get(
        principal["mcp_hash"], connection=db
    )
    row = (
        db.execute(
            select(users).where(users.c.id == principal["id"], users.c.disabled == 0)
        )
        .mappings()
        .first()
    )
    if not record or not row:
        raise OperationError("MCP access token is no longer valid.", 401)
    value = json.loads(bytes(record["content"]))
    roles = accounts.role_ids(db, row["id"])
    if value["expires"] <= time.time() or not administrator(public(row, roles)):
        raise OperationError("MCP access token is no longer valid.", 401)
    return {**row, "roles": roles, "mcp_scopes": value["scopes"]}


class Tokens:
    def __init__(self, accounts):
        self.accounts = accounts

    def list(self, principal):
        with self.accounts.storage.engine.connect() as db:
            owner = self.accounts.actor(db, principal)
            return self._list(owner["id"], db)

    def _list(self, identifier, connection):
        return [
            {"id": row["name"], **json.loads(bytes(row["content"]))}
            for row in connection.execute(
                select(documents)
                .where(
                    documents.c.namespace == NAMESPACE, documents.c.scope == identifier
                )
                .order_by(documents.c.updated.desc())
            ).mappings()
        ]

    def create(self, principal, body):
        if set(body) - {"name", "days", "scopes"}:
            raise OperationError("Provide name, days and scopes only.")
        name, days, scopes = (
            body.get("name"),
            body.get("days", 7),
            body.get("scopes", ["read"]),
        )
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
            raise OperationError("Use a token name of 1–80 characters.")
        if type(days) is not int or not 1 <= days <= 30:
            raise OperationError("Token lifetime must be 1–30 days.")
        if (
            not isinstance(scopes, list)
            or not scopes
            or any(s not in SCOPES for s in scopes)
            or "read" not in scopes
        ):
            raise OperationError(
                "Choose read and optional configure/activate permissions."
            )
        with self.accounts.storage.transaction() as db:
            self.accounts.lock(db)
            owner = self.accounts.actor(db, principal)
            if (
                not administrator(public(owner, owner["roles"]))
                or "mcp_hash" in principal
            ):
                raise OperationError(
                    "Use an administrator browser session to manage MCP tokens.", 403
                )
            store = self.accounts.storage.documents(NAMESPACE, owner["id"])
            # Expired tokens are bounded and discarded when creating a new credential.
            for record in self._list(owner["id"], db):
                if record["expires"] <= time.time():
                    db.execute(
                        delete(documents).where(
                            documents.c.namespace == NAMESPACE,
                            documents.c.scope == owner["id"],
                            documents.c.name == record["id"],
                        )
                    )
            active = db.execute(
                select(documents.c.name).where(
                    documents.c.namespace == NAMESPACE, documents.c.scope == owner["id"]
                )
            ).all()
            if len(active) >= 20:
                raise OperationError(
                    "Revoke an existing token before creating another (limit 20).", 409
                )
            token = PREFIX + owner["id"] + "_" + secrets.token_urlsafe(32)
            value = {
                "name": name.strip(),
                "created": time.time(),
                "expires": time.time() + days * 86400,
                "scopes": sorted(set(scopes)),
            }
            store.put_json(
                token_hash(token), value, expected_revision=None, connection=db
            )
            self.accounts.audit(
                db, self.accounts.identity(owner), "mcp.token_created", owner["id"]
            )
            return {"id": token_hash(token), **value, "token": token}

    def revoke(self, principal, identifier):
        with self.accounts.storage.transaction() as db:
            self.accounts.lock(db)
            owner = self.accounts.actor(db, principal)
            if (
                not administrator(public(owner, owner["roles"]))
                or "mcp_hash" in principal
            ):
                raise OperationError(
                    "Use an administrator browser session to manage MCP tokens.", 403
                )
            db.execute(
                delete(documents).where(
                    documents.c.namespace == NAMESPACE,
                    documents.c.scope == owner["id"],
                    documents.c.name == identifier,
                )
            )
            self.accounts.audit(
                db, self.accounts.identity(owner), "mcp.token_revoked", owner["id"]
            )

    def authenticate(self, token):
        if not isinstance(token, str) or not re.fullmatch(
            PREFIX + r"[0-9a-f]{32}_[A-Za-z0-9_-]{43}", token
        ):
            raise OperationError("Provide a valid MCP bearer token.", 401)
        principal = {"id": token[6:38], "mcp_hash": token_hash(token)}
        with self.accounts.storage.engine.connect() as db:
            row = self.accounts.actor(db, principal)
        return principal, public(row, row["roles"]), row["mcp_scopes"]

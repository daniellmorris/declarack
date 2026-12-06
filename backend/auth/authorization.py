"""Shared request/operation boundary; unclassified installation APIs fail closed."""

import hashlib
import time
from contextvars import ContextVar

from sqlalchemy import delete, select

from backend.auth.policy import Policy, administrator, supported
from backend.errors import OperationError
from backend.storage.schema import documents

current_authorization = ContextVar("declarack_authorization", default=None)


def policy(dashboard):
    return dashboard.policy if dashboard is not None else Policy()


def require_api(user, path, method, dashboard):
    if administrator(user):
        return
    if user.get("anonymous"):
        access = policy(dashboard).anonymous
        if method == "GET" and access.checks:
            if path == "/api/v1/checks":
                return
            if path.startswith("/api/v1/checks/"):
                if path.removeprefix("/api/v1/checks/") in access.checks:
                    return
                raise OperationError("Unknown check.", 404)
        if (method == "GET" and path in ("/api/v1/auth/session", "/api/v1/targets")) or (
            method == "POST" and path == "/api/v1/auth/login"
        ) or (method == "POST" and path.startswith("/api/v1/targets/")
              and "/operations/" in path and path.endswith("/run")):
            return
        raise OperationError("Permission denied.", 403)
    if path in (
        "/api/v1/auth/session",
        "/api/v1/auth/login",
        "/api/v1/auth/logout",
    ) or (method == "GET" and path in ("/api/v1/targets", "/api/v1/roles")):
        return
    if path == "/api/v1/users" or path.startswith("/api/v1/users/"):
        permission = "system.users.read" if method == "GET" else "system.users.manage"
        if policy(dashboard).allowed(user, permission):
            return
    if (
        method == "POST"
        and path.startswith("/api/v1/targets/")
        and "/operations/" in path
        and path.endswith("/run")
    ):
        return  # Dashboard.run performs the target/operation check with typed inputs.
    raise OperationError("Permission denied.", 403)


def operation_guard(get_dashboard, accounts, principal):
    def guard(target_id, operation, inputs, *response):
        dashboard = get_dashboard()
        opens, transports = {}, {}
        for feature in dashboard.views.values():
            for action in feature.get("actions", []):
                terminal = action.get("terminal")
                if terminal:
                    opens[action["operation"]] = terminal
                    for name in ("read", "write", "resize", "close"):
                        transports[terminal[name]] = name
        leases = accounts.storage.documents("framework.auth.leases")
        if response:
            if operation not in opens and not (
                operation in transports and transports.get(operation) == "close"
            ):
                return
            if (
                operation in opens
                and isinstance(response[0], dict)
                and response[0].get("session")
            ):
                leases.put_json(
                    hashlib.sha256(response[0]["session"].encode()).hexdigest(),
                    {
                        "user": principal["id"],
                        "target": target_id,
                        "operation": operation,
                        "expires": time.time() + 3600,
                    },
                )
            if (
                operation in transports
                and transports.get(operation) == "close"
                and inputs.get("session")
            ):
                leases.delete(hashlib.sha256(inputs["session"].encode()).hexdigest())
            with accounts.storage.transaction() as db:
                retained = (
                    select(documents.c.name)
                    .where(documents.c.namespace == "framework.auth.leases")
                    .order_by(documents.c.updated.desc())
                    .limit(1000)
                )
                db.execute(
                    delete(documents).where(
                        documents.c.namespace == "framework.auth.leases",
                        (documents.c.updated < time.time() - 3600)
                        | documents.c.name.not_in(retained),
                    )
                )
            return
        user = accounts.current(principal)
        active = policy(dashboard)
        if operation in transports and not administrator(user):
            token = inputs.get("session")
            lease = (
                leases.get_json(hashlib.sha256(str(token).encode()).hexdigest())
                if token
                else None
            )
            if (
                not lease
                or lease.get("expires", 0) <= time.time()
                or lease["user"] != user["id"]
                or lease["target"] != target_id
                or operation not in opens.get(lease["operation"], {}).values()
                or not active.allowed(user, lease["operation"], target_id)
            ):
                raise OperationError("Session unavailable or permission revoked.", 403)
        elif not active.allowed(user, operation, target_id) or (
            not administrator(user)
            and not supported(
                dashboard.targets.get(target_id, (None, None, None, {}))[3].get(
                    operation, {}
                )
            )
        ):
            raise OperationError("Operation permission denied.", 403)

    return guard

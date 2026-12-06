"""Explicit public dashboards, using ordinary roles and fixed read-source inputs."""

from collections import OrderedDict
from copy import deepcopy
from threading import Lock
from time import monotonic

from backend.errors import ConfigError, OperationError
from backend.input_schema import arguments
from backend.page_composition import walk_blocks


class AnonymousAccess:
    def __init__(self, value, policy, pages, operations, views, checks):
        self.roles = []
        self.pages = []
        self.sources = []
        self.checks = []
        self.policy = policy
        self._requests = OrderedDict()
        self._lock = Lock()
        if value is None:
            return
        if not isinstance(value, dict) or set(value) - {"roles", "pages", "checks"}:
            raise ConfigError("auth.anonymous accepts roles, pages and checks only.")
        for key in ("roles", "pages", "checks"):
            values = value.get(key, [])
            if (
                not isinstance(values, list)
                or len(values) > (256 if key == "checks" else 30)
                or any(not isinstance(v, str) for v in values)
                or len(set(values)) != len(values)
            ):
                raise ConfigError(f"auth.anonymous.{key}: provide explicit unique IDs.")
        self.roles = list(value.get("roles", []))
        self.pages = list(value.get("pages", []))
        self.checks = list(value.get("checks", []))
        if not self.pages and not self.checks:
            raise ConfigError("Select anonymous dashboards or checks.")
        if self.pages and not self.roles:
            raise ConfigError("Anonymous dashboards require explicit roles.")
        if any(c not in checks for c in self.checks):
            raise ConfigError("Anonymous checks must name existing check IDs.")
        if any(r not in policy.roles or r == "administrator" for r in self.roles):
            raise ConfigError(
                "Anonymous access requires known non-administrator roles."
            )
        known = {p["id"]: p for p in pages}
        if any(p not in known for p in self.pages):
            raise ConfigError("Anonymous pages must name existing global dashboards.")
        inventories = {v["operation"] for v in views.values()}
        for name in self.pages:
            page = known[name]
            if any(b["type"] in ("form", "view") for b in walk_blocks(page["blocks"])):
                raise ConfigError(
                    "Anonymous dashboards support data blocks, not forms or resource views."
                )
            for source in page["sources"].values():
                target, operation = source["target"], source["operation"]
                binding = policy.targets[target][3][operation]
                if (
                    not policy.allowed(self.user(), operation, target)
                    or binding.get("execution", "foreground") != "foreground"
                    or not (
                        operations[operation].get("read_only")
                        or operation in inventories
                    )
                ):
                    raise ConfigError(
                        "Anonymous dashboard sources require explicitly granted foreground reads."
                    )
                self.sources.append(deepcopy(source))
        permitted = {(s["target"], s["operation"]) for s in self.sources}
        for role in self.roles:
            for grant in policy.roles[role]["grants"]:
                if not grant.get("targets") or any(
                    (target, op) not in permitted
                    for target in grant["targets"]
                    for op in grant["operations"]
                ):
                    raise ConfigError(
                        "Anonymous roles may grant only the selected dashboard sources."
                    )

    def admit(self, peer):
        """Bound read traffic per controller; forwarded headers are not trusted here."""
        now = monotonic()
        with self._lock:
            for key in ("global", "peer:" + str(peer)):
                began, count = self._requests.get(key, (now, 0))
                if now - began >= 60:
                    began, count = now, 0
                if count >= (1200 if key == "global" else 120):
                    raise OperationError(
                        "Anonymous request limit reached. Try again shortly.", 429
                    )
                self._requests[key] = (began, count + 1)
                self._requests.move_to_end(key)
            while len(self._requests) > 1001:
                self._requests.popitem(last=False)

    @property
    def enabled(self):
        return bool(self.pages or self.checks)

    def user(self):
        return {
            "id": "anonymous",
            "username": "Anonymous",
            "role": "anonymous",
            "roles": list(self.roles),
            "anonymous": True,
            "disabled": False,
        }

    def guard(self, target, operation, inputs, *response):
        if response:
            return
        if not self.enabled:
            raise OperationError("Anonymous access is disabled.", 401)
        for source in self.sources:
            if source["target"] == target and source["operation"] == operation:
                binding = self.policy.targets[target][3][operation]
                if arguments(binding.get("inputs", {}), inputs) == source["inputs"]:
                    return
        raise OperationError("Anonymous dashboard source permission denied.", 403)

    def check_status(self, result):
        """Publish status/history only; probe errors and definitions remain private."""

        def status(check):
            keys = (
                "id",
                "title",
                "state",
                "checked",
                "last_success",
                "every",
                "failures",
                "successes",
                "enabled",
                "paused",
            )
            return {
                **{k: check[k] for k in keys if k in check},
                "message": "Status: " + check["state"],
            }

        if "checks" in result:
            return {
                "checks": [
                    status(c) for c in result["checks"] if c["id"] in self.checks
                ]
            }
        if result["check"]["id"] not in self.checks:
            raise OperationError("Unknown check.", 404)
        return {
            "check": status(result["check"]),
            "history": [
                {
                    **{
                        k: row[k]
                        for k in (
                            "sequence",
                            "checked",
                            "ok",
                            "duration_ms",
                            "state",
                            "transition",
                        )
                        if k in row
                    },
                    "message": "Check passed." if row["ok"] else "Check failed.",
                }
                for row in result.get("history", [])
            ],
        }

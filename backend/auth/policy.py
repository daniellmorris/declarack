"""Configuration-owned roles and a default-deny permission evaluator."""

import hashlib
import json
import re
from copy import deepcopy

from backend.errors import ConfigError, OperationError

ADMIN = "administrator"
SYSTEM = {"system.users.read", "system.users.manage"}


def administrator(user):
    return ADMIN in user.get("roles", [ADMIN] if user.get("role") == "admin" else [])


class Policy:
    def __init__(self, roles=None, targets=None):
        self.targets = targets or {}
        self.roles = {
            ADMIN: {"label": "Administrator", "protected": True, "grants": []}
        }
        if roles is None:
            roles = {}
        if not isinstance(roles, dict):
            raise ConfigError("roles must be a mapping.")
        for name, role in roles.items():
            if (
                not isinstance(name, str)
                or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", name)
                or name in (ADMIN, "admin")
            ):
                raise ConfigError(
                    "Choose a non-reserved role ID of lowercase letters, numbers, underscores or hyphens."
                )
            if not isinstance(role, dict) or set(role) - {"label", "grants"}:
                raise ConfigError(f"{name}: role requires label and grants.")
            label, grants = role.get("label", name), role.get("grants", [])
            if (
                not isinstance(label, str)
                or not label.strip()
                or len(label) > 120
                or not isinstance(grants, list)
                or len(grants) > 100
            ):
                raise ConfigError(f"{name}: invalid role label or grants.")
            for grant in grants:
                if not isinstance(grant, dict) or set(grant) - {
                    "operations",
                    "targets",
                }:
                    raise ConfigError(
                        f"{name}: grants accept operations and targets only."
                    )
                operations, scope = grant.get("operations"), grant.get("targets", [])
                if (
                    not isinstance(operations, list)
                    or not operations
                    or len(operations) > 500
                    or any(not isinstance(op, str) for op in operations)
                ):
                    raise ConfigError(f"{name}: grant explicit operation IDs.")
                if not isinstance(scope, list) or any(
                    not isinstance(target, str) or target not in self.targets
                    for target in scope
                ):
                    raise ConfigError(f"{name}: grant known target IDs.")
                for op in operations:
                    if op.startswith("system."):
                        if op not in SYSTEM or scope:
                            raise ConfigError(
                                f"{name}: unknown or administrator-only installation permission {op}."
                            )
                    elif not scope or any(op not in self.targets[t][3] for t in scope):
                        raise ConfigError(
                            f"{name}: {op} must be available on every granted target."
                        )
            self.roles[name] = {
                "label": label,
                "protected": False,
                "grants": deepcopy(grants),
            }

    def revision(self, user):
        return hashlib.sha256(
            json.dumps(
                [
                    self.roles,
                    getattr(getattr(self, "anonymous", None), "pages", []),
                    getattr(getattr(self, "anonymous", None), "sources", []),
                    getattr(getattr(self, "anonymous", None), "checks", []),
                    sorted(user.get("roles", [])),
                    {t: sorted(v[3]) for t, v in self.targets.items()},
                ],
                sort_keys=True,
            ).encode()
        ).hexdigest()

    def allowed(self, user, operation, target=None):
        if administrator(user):
            return True
        if operation == "system.users.read" and self.allowed(
            user, "system.users.manage"
        ):
            return True
        return any(
            operation in grant["operations"]
            and (
                target in grant.get("targets", [])
                if target is not None
                else not grant.get("targets")
            )
            for role in user.get("roles", [])
            for grant in self.roles.get(role, {}).get("grants", [])
        )

    def covers(self, user, role_ids):
        if (
            not isinstance(role_ids, list)
            or not role_ids
            or len(role_ids) > 30
            or any(not isinstance(r, str) or r not in self.roles for r in role_ids)
            or len(set(role_ids)) != len(role_ids)
        ):
            raise OperationError("Assign one or more known active role IDs.")
        for name in role_ids:
            if name == ADMIN and not administrator(user):
                raise OperationError(
                    "Only an administrator can assign Administrator.", 403
                )
            for grant in self.roles[name]["grants"]:
                if any(
                    not self.allowed(user, op, target)
                    for op in grant["operations"]
                    for target in (grant.get("targets") or [None])
                ):
                    raise OperationError(
                        "You cannot manage an account with permissions beyond your own.",
                        403,
                    )

    def capabilities(self, user):
        return {
            "administrator": administrator(user),
            "anonymous": bool(user.get("anonymous")),
            "checks.read": administrator(user) or bool(user.get("anonymous") and self.anonymous.checks),
            **{op: self.allowed(user, op) for op in SYSTEM},
        }

    def public(self, source, user):
        value = deepcopy(source)
        value["authorization_revision"] = self.revision(user)
        if administrator(user):
            value["settings_sections"] = [
                "configuration",
                "history",
                "users",
                "roles",
                "credentials",
                "notifications",
                "environments",
                "mcp",
            ]
            value["capabilities"] = self.capabilities(user)
            return value
        targets = []
        for target in value["targets"]:
            allowed = lambda op: self.allowed(user, op, target["id"]) and supported(
                self.targets[target["id"]][3].get(op, {})
            )
            views = []
            for feature in target["views"]:
                if not allowed(feature["operation"]):
                    continue
                if feature.get("selector") and not allowed(
                    feature["selector"]["operation"]
                ):
                    continue
                if feature.get("details") and not allowed(
                    feature["details"]["operation"]
                ):
                    feature.pop("details")
                original_actions = feature["actions"]
                feature["actions"] = [
                    a for a in original_actions if allowed(a["operation"])
                ]
                for action in feature["actions"]:
                    action.pop("bulk", None)
                # Interactive transport permissions are leased by an authorized open.
                transports = {
                    op
                    for a in feature["actions"]
                    if a.get("terminal")
                    for key, op in a["terminal"].items()
                    if key in ("read", "write", "resize", "close")
                }
                feature["actions"] += [
                    a
                    for a in original_actions
                    if a.get("hidden")
                    and a["operation"] in transports
                    and a not in feature["actions"]
                ]
                if "workflow" in feature:
                    workflow = feature["workflow"]
                    workflow["actions"] = [
                        a
                        for a in workflow.get("actions", [])
                        if allowed(a["operation"])
                    ]
                    lookups = [
                        f["options_from"]["operation"]
                        for f in workflow.get("fields", [])
                        if "options_from" in f
                    ]
                    if not workflow["actions"] or not all(
                        allowed(op) for op in lookups
                    ):
                        feature.pop("workflow")
                for section in ("related", "children"):
                    if feature.get(section) and not related_allowed(
                        feature[section], allowed
                    ):
                        feature.pop(section)
                views.append(feature)
            target["views"] = views
            if views or any(allowed(op) for op in self.targets[target["id"]][3]):
                targets.append(target)
        from backend.form_options import operations as option_operations
        from backend.page_composition import walk_blocks

        visible = {target['id']: {view['id'] for view in target['views']} for target in targets}

        def page_operation_allowed(owner, operation):
            return self.allowed(user, operation, owner) and supported(
                self.targets[owner][3].get(operation, {})
            )

        def page_allowed(page):
            if any(not page_operation_allowed(source['target'], source['operation'])
                   for source in page['sources'].values()):
                return False
            for block in walk_blocks(page['blocks']):
                if block['type'] == 'view' and block['view'] not in visible.get(block['target'], set()):
                    return False
                if block['type'] == 'form':
                    workflow = block['workflow']
                    operations = [action['operation'] for action in workflow['actions']]
                    operations.extend(option_operations(workflow))
                    if any(not page_operation_allowed(block['target'], operation) for operation in operations):
                        return False
            return True

        for target in targets:
            target['pages'] = [page for page in target.get('pages', []) if page_allowed(page)]
        if user.get("anonymous"):
            for target in targets:
                target["views"] = []
                target["pages"] = []
            value["pages"] = [p for p in value.get("pages", []) if p["id"] in self.anonymous.pages]
            for page in value["pages"]:
                for block in walk_blocks(page["blocks"]):
                    block.pop("target", None)
                    block.pop("view", None)
        value["targets"] = targets
        ids = {t["id"] for t in targets}
        value["pages"] = [
            p
            for p in value.get("pages", [])
            if page_allowed(p)
        ]
        pages = {p["id"] for p in value["pages"]}
        value["batches"] = []
        sections = ["users"] if any(self.allowed(user, p) for p in SYSTEM) else []
        value["settings_sections"] = sections
        value["settings"] = bool(sections)
        for env in value.get("environments", []):
            env["targets"] = [t for t in env["targets"] if t in ids]
            env["pages"] = [p for p in env["pages"] if p in pages]
            env["batches"] = []
            env["navigation"] = [
                n
                for n in env["navigation"]
                if (
                    n.get("page") in pages
                    or n.get("item") in ("environments", "targets")
                    or (n.get("item") == "settings" and sections)
                )
            ]
        value["environments"] = [
            e
            for e in value.get("environments", [])
            if e["id"] == "root" or e["targets"] or e["pages"]
        ]
        if user.get("anonymous"):
            value["environments"] = [{
                "id": "root", "label": "Public dashboards", "targets": [],
                "pages": [p["id"] for p in value["pages"]], "batches": [],
                "navigation": [{"page": p["id"]} for p in value["pages"]] +
                              ([{"item": "checks"}] if self.anonymous.checks else []),
            }]
        value["capabilities"] = self.capabilities(user)
        return value


def related_allowed(definition, allowed):
    if isinstance(definition, list):
        return all(related_allowed(d, allowed) for d in definition)
    if not isinstance(definition, dict):
        return True
    return (
        not definition.get("operation") or allowed(definition["operation"])
    ) and all(
        related_allowed(v, allowed)
        for k, v in definition.items()
        if k in ("children", "panels", "sections")
    )


def supported(binding):
    # Background plans require scoped delegation before non-admin admission.
    return binding.get("execution", "foreground") != "background"

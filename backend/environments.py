"""Environment membership and ordered navigation, including the reserved root."""

from backend.configuration_types import mapping, named
from backend.errors import ConfigError

BUILTINS = {"environments", "targets", "checks", "operations", "settings"}


def environments(config, targets, pages, batches):
    page_ids = [page["id"] for page in pages]
    batch_ids = [batch["id"] for batch in batches]
    raw = mapping(
        config.get(
            "environments",
            {
                key: {"label": value[0].get("label", key), "targets": [key]}
                for key, value in targets.items()
                if key != "root"
            },
        ),
        "environments",
    )
    raw = {"root": {}, **raw}
    result = []
    for key, definition in raw.items():
        named(key, "environments")
        value = mapping(definition, key)
        if set(value) - {"label", "targets", "pages", "batches", "navigation"}:
            raise ConfigError(f"{key}: unsupported environment setting.")
        label = value.get("label", "Home" if key == "root" else key)
        if not isinstance(label, str) or not label.strip():
            raise ConfigError(f"{key}: environment label must be text.")
        entry = {"id": key, "label": label}
        for kind, allowed, default in (
            ("targets", targets, []),
            ("pages", page_ids, page_ids if key == "root" else []),
            ("batches", batch_ids, []),
        ):
            members = value.get(kind, default)
            if (
                not isinstance(members, list)
                or any(
                    not isinstance(item, str) or item not in allowed for item in members
                )
                or len(members) != len(set(members))
            ):
                raise ConfigError(f"{key}: unknown or duplicate environment {kind}.")
            entry[kind] = members
        defaults = (
            [
                {"item": item}
                for item in ("environments", "targets", "checks", "operations")
            ]
            if key == "root"
            else []
        )
        defaults += [{"page": item} for item in entry["pages"]]
        defaults += [{"batch": item} for item in entry["batches"]]
        if key == "root":
            defaults += [{"item": "settings"}]
        navigation = value.get("navigation", defaults)
        if not isinstance(navigation, list):
            raise ConfigError(f"{key}: navigation must be a list.")
        seen = set()
        for item in navigation:
            item = mapping(item, f"{key}.navigation")
            kinds = set(item) & {"item", "page", "batch"}
            if len(kinds) != 1 or set(item) - {
                "item",
                "page",
                "batch",
                "label",
                "group",
            }:
                raise ConfigError(
                    f"{key}: navigation requires one item, page or batch."
                )
            kind = next(iter(kinds))
            identifier = item[kind]
            allowed = (
                BUILTINS
                if kind == "item" and key == "root"
                else entry.get({"page": "pages", "batch": "batches"}.get(kind), [])
            )
            if not isinstance(identifier, str) or identifier not in allowed:
                raise ConfigError(f"{key}: unknown or unassigned navigation {kind}.")
            for field in ("label", "group"):
                if field in item and (
                    not isinstance(item[field], str) or not item[field].strip()
                ):
                    raise ConfigError(f"{key}: navigation {field} must be text.")
            identity = (kind, identifier)
            if identity in seen:
                raise ConfigError(f"{key}: duplicate navigation entry.")
            seen.add(identity)
        entry["navigation"] = navigation
        result.append(entry)
    return result

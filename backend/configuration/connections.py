"""Review connection edits against the effective configuration without rewriting other sources."""

from copy import deepcopy

import yaml

from backend.configuration.editor import documents
from backend.dashboard_core import Dashboard
from backend.errors import OperationError
from backend.integration_templates import COMMON, TOKEN, parameters, resolved_fields


def value_at(value, path):
    for key in path:
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


def source_for(sources, target_id, path):
    for name, document in reversed(list(sources.items())):
        value = document["targets"][target_id]
        for key in path:
            if not isinstance(value, dict):
                return None
            if key not in value:
                break
            value = value[key]
        else:
            return name
    return None


def field_paths(value, path=()):
    for key, item in value.items():
        child = (*path, key)
        if isinstance(item, dict):
            yield from field_paths(item, child)
        elif isinstance(item, str) and (match := TOKEN.fullmatch(item)):
            yield match[1], child


def connection_fields(templates, target, config):
    matches = []
    for template in templates.values():
        shape = template["document"]["targets"].get("{{id}}")
        if not isinstance(shape, dict) or shape.get("connection") != target["connection"]:
            continue
        if ("ssh_tunnel" in shape) != ("ssh_tunnel" in target):
            continue
        if "swarm" in shape and shape["swarm"] != target.get("swarm", False):
            continue
        paths = dict(field_paths(shape))
        fields = [COMMON[1], *resolved_fields(template, config, include_credential_types=True)]
        editable = [(field, paths[field["key"]]) for field in fields if field["key"] in paths]
        matches.append((len(editable), "swarm" in shape, editable))
    return max(matches, key=lambda match: match[:2], default=(0, False, []))[2]


class ConnectionEditor:
    def __init__(self, editor, target_id):
        self.editor = editor
        self.target_id = target_id

    def _snapshot(self):
        current = self.editor.settings.read()
        files = current.get("files") or [
            {"path": self.editor.settings.path.name, "yaml": current["yaml"]}
        ]
        config = current.get("config") or documents(files)
        target = config.get("targets", {}).get(self.target_id)
        sources = {}
        for file in sorted(files, key=lambda entry: entry["path"]):
            document = documents([file])
            if self.target_id in document.get("targets", {}):
                sources[file["path"]] = document
        return current, config, target, sources

    def _fields(self, target, config, sources):
        if not target:
            return []
        fields = []
        for field, path in connection_fields(
            self.editor.dashboard.integration_templates, target, config
        ):
            owner = source_for(sources, self.target_id, path)
            value = value_at(target, path)
            if value is None:
                value = field.get("default", "")
                if field["key"] == "label":
                    value = self.target_id
            fields.append((
                {**field, "value": value, "source": owner, "document": owner or next(reversed(sources), None)},
                path,
            ))
        return fields

    def catalog(self):
        current, config, target, sources = self._snapshot()
        active = self.editor.dashboard.targets.get(self.target_id)
        if active is None:
            raise OperationError("Unknown active target.", 404)
        return {
            "label": active[0].get("label", self.target_id),
            "connection": active[0]["connection"],
            "directory": bool(current.get("directory")),
            "sources": list(sources) if current.get("directory") else [],
            "pending_activation": bool(current.get("pending_activation")),
            "revision": current["revision"],
            "editable": bool(current.get("editable") or current.get("writable")),
            "fields": [field for field, _ in self._fields(target, config, sources)],
        }

    def draft(self, body):
        current, config, target, sources = self._snapshot()
        if body.get("revision") != current["revision"]:
            raise OperationError("Configuration changed. Refresh the connection before reviewing.", 409)
        if not (current.get("editable") or current.get("writable")):
            raise OperationError("Configuration editing is disabled.", 409)
        source, changes = body.get("path"), body.get("values")
        if not isinstance(source, str) or source not in sources:
            raise OperationError("Choose a document that defines this target.")
        if not isinstance(changes, dict) or not changes:
            raise OperationError("Change at least one connection field.")
        fields = {field["key"]: (field, path) for field, path in self._fields(target, config, sources)}
        document = deepcopy(sources[source])
        expected = {}
        for name, value in changes.items():
            if name not in fields or fields[name][0]["document"] != source:
                raise OperationError("Edit connection fields in the document that supplies them.")
            field, path = fields[name]
            validated = parameters([field], {name: value})[name]
            expected[path] = None if validated == "" else validated
            parent = document["targets"][self.target_id]
            for key in path[:-1]:
                parent = parent.setdefault(key, {})
            if validated == "":
                parent.pop(path[-1], None)
            else:
                parent[path[-1]] = validated

        draft = {
            "revision": current["revision"],
            "path": source,
            "existing": True,
            "yaml": yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        }
        review = self.editor.review(draft)
        merged = yaml.safe_load(review["merged_yaml"])["targets"][self.target_id]
        for path, expected_value in expected.items():
            if value_at(merged, path) != expected_value:
                raise OperationError("Another document supplies the effective value. Change that document in YAML.")
        return {"draft": draft, "review": review}

    def candidate(self, review):
        return Dashboard(
            yaml.safe_load(review["merged_yaml"]), self.editor.dashboard.registry
        )

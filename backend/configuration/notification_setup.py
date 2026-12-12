"""Adapter-defined notification setup forms use the shared destination editor."""

from copy import deepcopy

from backend.configuration.forms import definitions
from backend.configuration.notifications import NotificationEditor
from backend.errors import OperationError
from backend.workflow_schema import validate_workflow


class NotificationSetup:
    def __init__(self, editor):
        self.editor = editor
        self.destinations = NotificationEditor(editor)

    def catalog(self):
        current, files, config, _ = self.destinations.snapshot()
        forms = definitions(config, self.editor.dashboard.registry.configuration_forms)
        form = deepcopy(forms["notifications-select"])
        for field in form["fields"]:
            if field["key"] == "template":
                field["choices"] = {
                    "": "Choose…",
                    **{
                        key: value["title"]
                        for key, value in forms.items()
                        if value.get("purpose") == "notification"
                    },
                }
        return {
            "form": form,
            "entry": {"revision": current["revision"]},
            "creating": True,
            "editable": bool(current.get("editable") or current.get("writable")),
            "pending_activation": current.get("pending_activation", False),
        }

    def form(self, body):
        current, files, config, _ = self.destinations.snapshot()
        if body.get("revision") != current["revision"]:
            raise OperationError(
                "Configuration changed. Reopen destination setup.", 409
            )
        forms = definitions(config, self.editor.dashboard.registry.configuration_forms)
        template = forms.get(body.get("template"), {})
        if template.get("purpose") != "notification":
            raise OperationError("Choose a notification service.")
        form = deepcopy(forms["notifications-edit"])
        form["title"] = template["title"]
        form.setdefault("defaults", {}).update(template.get("defaults", {}))
        form["fields"].extend(
            {**deepcopy(field), "section": "service"}
            for field in template.get("fields", [])
        )
        for action in form["actions"]:
            if action.get("operation") == "review":
                action.setdefault("map", {})["profile"] = (
                    "form.($merge(["
                    + template["profile"]
                    + ', {"label":label,"enabled":enabled}]))'
                )
        validate_workflow(form, "notifications-edit")
        result = self.catalog()
        return {
            **result,
            "form": form,
            "description": template.get("description", ""),
            "documentation": template.get("documentation"),
            "entry": {
                "revision": current["revision"],
                "path": "45-notifications.yaml"
                if current.get("directory")
                else files[0]["path"],
            },
        }

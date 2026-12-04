"""Page/view composition contracts use disposable in-memory fixture execution."""

import unittest
from copy import deepcopy

from backend.adapter_registry import Registry
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError


class PageComposition(unittest.TestCase):
    def setUp(self):
        self.registry = Registry()
        self.registry.connection(
            "fixture", lambda settings: settings, lambda state: "fixture"
        )
        self.registry.executor(
            "fixture.call",
            "fixture",
            lambda binding, schema: None,
            lambda state, binding, inputs: {
                "items": [{"id": "one", "name": state["label"]}]
            },
        )
        self.registry.operations = {
            "items.list": {
                "read_only": True,
                "bindings": {"fixture": {"executor": "fixture.call"}},
            },
            "items.save": {
                "bindings": {
                    "fixture": {
                        "executor": "fixture.call",
                        "inputs": {"id": {"type": "string"}},
                    }
                }
            },
        }
        self.registry.views = {
            "items": {
                "title": "Items",
                "operation": "items.list",
                "rows": "items",
                "columns": [{"label": "Name", "value": "name"}],
                "actions": [
                    {"label": "Save", "operation": "items.save", "row": {"id": "id"}}
                ],
            }
        }
        self.config = {
            "targets": {
                key: {"connection": "fixture", "label": key, "pages": ["items"]}
                for key in ("production", "staging")
            }
        }

    def test_target_templates_bind_independently(self):
        dashboard = Dashboard(self.config, self.registry)
        targets = dashboard.public()["targets"]
        self.assertEqual(targets[0]["pages"][0]["blocks"][0]["target"], "production")
        self.assertEqual(targets[1]["pages"][0]["blocks"][0]["target"], "staging")
        self.assertNotIn("target", self.registry.views["items"])

    def test_composed_page_can_enable_a_view_without_a_standalone_target_page(self):
        self.config["targets"]["production"]["pages"] = []
        self.config["pages"] = {
            "editorial": {
                "title": "Editorial",
                "sources": {
                    "inventory": {"target": "production", "operation": "items.list"}
                },
                "blocks": [
                    {
                        "id": "articles",
                        "type": "view",
                        "view": "items",
                        "target": "production",
                        "refresh": ["inventory"],
                    }
                ],
            }
        }
        dashboard = Dashboard(self.config, self.registry)
        self.assertEqual(dashboard.public()["targets"][0]["views"][0]["id"], "items")
        self.assertEqual(dashboard.pages[0]["blocks"][0]["refresh"], ["inventory"])

    def test_form_only_page_has_typed_actions_and_no_view_requirement(self):
        self.config["targets"]["production"]["pages"] = []
        self.config["pages"] = {
            "edit": {
                "title": "Edit",
                "blocks": [
                    {
                        "id": "form",
                        "type": "form",
                        "title": "Save item",
                        "target": "production",
                        "workflow": {
                            "fields": [{"key": "id", "label": "Item ID"}],
                            "actions": [
                                {
                                    "label": "Save",
                                    "operation": "items.save",
                                    "bind": {"id": "form.id"},
                                }
                            ],
                        },
                    }
                ],
            }
        }
        dashboard = Dashboard(self.config, self.registry)
        self.assertEqual(
            dashboard.pages[0]["blocks"][0]["workflow"]["actions"][0]["inputs"]["id"][
                "type"
            ],
            "string",
        )
        self.assertEqual(dashboard.public()["targets"][0]["views"], [])

    def test_standalone_form_lookups_accept_read_only_operations_and_enforce_manual(self):
        self.test_form_only_page_has_typed_actions_and_no_view_requirement()
        self.registry.views = {}
        self.config["targets"]["staging"]["pages"] = []
        field = self.config["pages"]["edit"]["blocks"][0]["workflow"]["fields"][0]
        field.update(type="select", options_from={"operation": "items.list", "rows": "items", "value": "id", "label": "name"})
        Dashboard(self.config, self.registry)
        self.registry.operations["items.list"]["on_demand"] = True
        with self.assertRaisesRegex(ConfigError, "manual loading"):
            Dashboard(self.config, self.registry)
        field["options_from"]["manual"] = True
        Dashboard(self.config, self.registry)

    def test_read_only_operation_supports_a_page_without_views(self):
        self.config["targets"]["production"]["pages"] = []
        self.config["pages"] = {
            "count": {
                "title": "Count",
                "sources": {
                    "items": {"target": "production", "operation": "items.list"}
                },
                "blocks": [
                    {
                        "id": "count",
                        "type": "metric",
                        "title": "Count",
                        "value": "$count(data.items.items)",
                    }
                ],
            }
        }
        dashboard = Dashboard(self.config, self.registry)
        self.assertEqual(
            dashboard.run("production", "items.list", {})["items"][0]["name"],
            "production",
        )

    def test_invalid_bindings_refresh_and_removed_contracts_fail(self):
        for field in ("features", "views"):
            candidate = deepcopy(self.config)
            candidate["targets"]["production"][field] = ["items"]
            with self.subTest(field=field), self.assertRaises(ConfigError):
                Dashboard(candidate, self.registry)
        self.config["pages"] = {
            "bad": {
                "title": "Bad",
                "blocks": [
                    {
                        "id": "x",
                        "type": "view",
                        "view": "items",
                        "target": "production",
                        "refresh": ["missing"],
                    }
                ],
            }
        }
        with self.assertRaises(ConfigError):
            Dashboard(self.config, self.registry)

    def test_operation_mapping_is_independent_of_page_presentation(self):
        self.registry.operations["items.list"]["map"] = "items"
        dashboard = Dashboard(self.config, self.registry)
        self.assertEqual(
            dashboard.run("production", "items.list", {}),
            [{"id": "one", "name": "production"}],
        )

    def test_form_only_target_survives_permission_filtering_for_its_writer(self):
        self.config['targets']['production']['pages'] = []
        self.config['roles'] = {'writer': {'label': 'Writer', 'grants': [{'targets': ['production'], 'operations': ['items.save']}]}}
        self.config['pages'] = {'edit': {'title': 'Edit', 'blocks': [{'id': 'form', 'type': 'form', 'title': 'Save item', 'target': 'production',
            'workflow': {'fields': [{'key': 'id', 'label': 'Item ID'}], 'actions': [{'label': 'Save', 'operation': 'items.save', 'bind': {'id': 'form.id'}}]}}]}}
        dashboard = Dashboard(self.config, self.registry)
        public = dashboard.policy.public(dashboard.public(), {'id': 'writer', 'roles': ['writer']})
        self.assertEqual([target['id'] for target in public['targets']], ['production'])
        self.assertEqual([page['id'] for page in public['pages']], ['edit'])

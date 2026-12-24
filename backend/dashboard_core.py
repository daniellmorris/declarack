"""Discovery and dispatch for deployment-managed dashboard definitions."""

from contextvars import ContextVar
from copy import deepcopy

from backend.configuration_types import mapping, named
from backend.errors import ConfigError, OperationError
from backend.input_schema import arguments, input_schema
from backend.view_schema import define_fields, related_operations

CURRENT_TARGET = ContextVar("declarack_current_target", default=None)


class Dashboard:
    def __init__(self, config, registry):
        from backend.credentials import Credentials
        self.credentials = Credentials(config.get("credentials", {}))
        from backend.page_composition import compose
        config, global_pages, bound_pages = compose(config, registry)
        self.registry = registry
        from backend.configuration.forms import definitions as configuration_forms
        self.configuration_forms = configuration_forms(config, registry.configuration_forms)
        self.operations = dict(registry.operations)
        self.views = dict(registry.views)
        self.integration_templates = dict(registry.integration_templates)
        self.targets = {}
        for kind in ("operations", "views", "integration_templates"):
            store = getattr(self, kind)
            for name, definition in mapping(config.get(kind, {}), kind).items():
                registry.add(store, name, mapping(definition, name))
        from backend.integration_templates import validate as validate_template

        for name, definition in self.integration_templates.items():
            validate_template(definition, name)
        for name, operation in self.operations.items():
            if type(operation.get('read_only', False)) is not bool:
                raise ConfigError(f'{name}: read_only must be boolean.')
            if 'map' in operation:
                from backend.view_schema import expression
                expression(operation['map'], name)
            bindings = mapping(operation.get("bindings"), name)
            if not bindings:
                raise ConfigError(f"{name}: define at least one binding.")
            for target_type, binding in bindings.items():
                target_type = named(target_type, name)
                binding = mapping(binding, name)
                executor = registry.executors.get(binding.get("executor"))
                if executor is None:
                    raise ConfigError(
                        f"{name}: unknown executor {binding.get('executor')}."
                    )
                if binding.get("execution", "foreground") not in ("foreground", "background"):
                    raise ConfigError(f"{name}: execution must be foreground or background.")
                schema = input_schema(binding.get("inputs", {}), name)
                executor.validate(binding, schema)
        for name, feature in self.views.items():
            if not isinstance(feature.get("title"), str):
                raise ConfigError(f"{name}: expected a title.")
            actions = feature.get("actions", [])
            if not isinstance(actions, list):
                raise ConfigError(f"{name}: expected a list of actions.")
            workflow = mapping(feature.get("workflow", {}), name)
            variants = mapping(feature.get("workflow_by_provider", {}), name)
            for provider, variant in variants.items():
                if not isinstance(provider, str):
                    raise ConfigError(f"{name}: invalid workflow provider.")
                mapping(variant, name)
            all_workflows = [workflow, *variants.values()]
            if any(
                not isinstance(definition.get("actions", []), list)
                for definition in all_workflows
            ):
                raise ConfigError(f"{name}: workflow actions must be lists.")
            workflow_actions = [
                action
                for definition in all_workflows
                for action in definition.get("actions", [])
            ]
            if not isinstance(workflow_actions, list):
                raise ConfigError(f"{name}: workflow actions must be a list.")
            from backend.workflow_schema import validate_workflow

            for definition in all_workflows:
                validate_workflow(definition, name)
            from backend.form_options import validate_sources

            option_sources = validate_sources(
                all_workflows, self.views, self.operations, name
            )
            references = [
                *option_sources,
                feature.get("operation"),
                *(
                    mapping(action, name).get("operation")
                    for action in workflow_actions
                ),
                *(mapping(action, name).get("operation") for action in actions),
            ]
            if "selector" in feature:
                references.append(mapping(feature["selector"], name).get("operation"))
            if "details" in feature:
                references.append(mapping(feature["details"], name).get("operation"))
            references.extend(related_operations(feature))
            for reference in references:
                if not isinstance(reference, str) or reference not in self.operations:
                    raise ConfigError(f"{name}: unknown operation {reference!r}.")
            if "environment" in feature:
                summary = mapping(feature["environment"], name)
                define_fields(summary.get("cards"), name + " environment cards")
                if not summary.get("cards"):
                    raise ConfigError(f"{name}: environment cards must not be empty.")
                operation = self.operations[feature["operation"]]
                if feature.get("manual") or operation.get("on_demand"):
                    raise ConfigError(
                        f"{name}: environment summaries cannot run on-demand operations."
                    )
                if any(
                    binding.get("inputs") for binding in operation["bindings"].values()
                ):
                    raise ConfigError(
                        f"{name}: environment summaries require an operation without inputs."
                    )
            from backend.view_schema import feature_settings

            feature_settings(feature, name)
            from backend.view_schema import capabilities

            capabilities(feature, self.operations, name)
            columns = feature.get("columns", [])
            define_fields(columns, name)
            if "details" in feature:
                details = feature["details"]
                define_fields(details.get("fields"), name)
                if self.operations[details["operation"]].get("on_demand"):
                    raise ConfigError(
                        f"{name}: on-demand operations cannot load automatically in detail views."
                    )
        for name, settings in mapping(config.get("targets"), "targets").items():
            named(name, "targets")
            settings = mapping(settings, name)
            connector = registry.connectors.get(settings.get("connection"))
            if connector is None:
                raise ConfigError(
                    f"{name}: unknown connection {settings.get('connection')}."
                )
            state = connector.prepare({**settings, "_credentials": self.credentials})
            provider = connector.describe(state)
            views = settings.get("views", [])
            if not isinstance(views, list):
                raise ConfigError(f"{name}: views must be a list.")
            if connector.bind is not None:
                state = connector.bind(state, name, config)
            available = {
                key: definition["bindings"][provider]
                for key, definition in self.operations.items()
                if provider in definition["bindings"]
            }
            for operation, binding in available.items():
                if (
                    registry.executors[binding["executor"]].connection
                    != settings["connection"]
                ):
                    raise ConfigError(
                        f"{name}: {operation} uses an incompatible executor."
                    )
            for feature in views:
                if not isinstance(feature, str) or feature not in self.views:
                    raise ConfigError(f"{name}: unknown feature {feature!r}.")
                definition = self.views[feature]
                if definition["operation"] not in available:
                    raise ConfigError(
                        f"{name}: feature {feature} has no compatible operation."
                    )
                detail_operation = definition.get("details", {}).get("operation")
                if detail_operation and detail_operation not in available:
                    raise ConfigError(
                        f"{name}: feature {feature} has no compatible detail operation."
                    )
            for feature_id in views:
                for action in self.views[feature_id].get("actions", []):
                    if action["operation"] not in available:
                        continue
                    for capability, roles in [
                        ("terminal", ("read", "write", "resize", "close")),
                        ("file_browser", ("read",)),
                    ]:
                        if capability in action and any(
                            action[capability][role] not in available for role in roles
                        ):
                            raise ConfigError(
                                f"{name}: incompatible {capability} transport operation."
                            )
            allowed = {
                operation
                for feature in views
                for operation in [
                    self.views[feature]["operation"],
                    *(
                        action["operation"]
                        for action in self.views[feature].get("actions", [])
                    ),
                ]
            }
            for feature in (self.views[key] for key in views):
                allowed.update(
                    [
                        feature.get("selector", {}).get("operation"),
                        feature.get("details", {}).get("operation"),
                    ]
                )
                workflow = feature.get("workflow_by_provider", {}).get(
                    provider, feature.get("workflow", {})
                )
                from backend.form_options import operations as option_operations

                workflow_operations = [
                    action["operation"] for action in workflow.get("actions", [])
                ] + option_operations(workflow, provider)
                if any(operation not in available for operation in workflow_operations):
                    raise ConfigError(
                        f"{name}: feature has an incompatible workflow operation."
                    )
                allowed.update(workflow_operations)
                related = related_operations(feature)
                if any(operation not in available for operation in related):
                    raise ConfigError(
                        f"{name}: feature has an incompatible related operation."
                    )
                allowed.update(related)
            for operation in settings.get('_page_operations', []):
                if operation not in available:
                    raise ConfigError(f'{name}: page operation {operation!r} is unavailable.')
                allowed.add(operation)
            self.targets[name] = (
                settings,
                state,
                provider,
                {key: value for key, value in available.items() if key in allowed},
            )
        from backend.auth.policy import Policy
        self.policy = Policy(config.get("roles"), self.targets)
        from backend.custom_pages import custom_pages

        self.pages = custom_pages({**config, 'pages': global_pages}, self.targets, self.operations, self.views)
        self.target_pages = {
            target: custom_pages({**config, 'pages': dict(definitions)}, self.targets, self.operations, self.views)
            for target, definitions in bound_pages.items()
        }
        from backend.batches import definitions as batch_definitions
        from backend.checks import definitions
        from backend.environments import environments

        self.batches = batch_definitions(config, self)
        self.environments = environments(config, self.targets, self.pages, self.batches)
        from backend.notification_templates import defaults as notification_defaults
        from backend.notifications import definitions as notification_definitions
        self.notification_defaults = notification_defaults(config)
        self.notifications = notification_definitions(config, registry)
        self.checks = definitions(config, self)
        auth = mapping(config.get("auth", {}), "auth")
        self.auth_config = {key: value for key, value in auth.items() if key != "anonymous"}
        if auth.get("provider", "local") != "local":
            raise ConfigError("Authentication uses local administrator accounts; set auth.provider to local.")
        if set(auth) - {"provider", "bootstrap_credential", "session_hours", "anonymous"}:
            raise ConfigError("Use auth.bootstrap_credential to seed the first administrator.")
        if "bootstrap_credential" in auth:
            self.credentials.get(auth["bootstrap_credential"], "basic")
        from backend.auth.anonymous import AnonymousAccess
        self.policy.anonymous = AnonymousAccess(
            auth.get("anonymous"), self.policy, self.pages, self.operations, self.views, self.checks
        )
        hours = auth.get("session_hours", 8)
        if type(hours) is not int or not 1 <= hours <= 168:
            raise ConfigError("auth.session_hours must be 1–168.")

    def page_metadata(self, page, provider):
        """Resolve navigation presentation for a target-bound page instance."""
        value = {**page}
        if provider in page.get('group_by_provider', {}):
            value['group'] = page['group_by_provider'][provider]
        blocks = page['blocks']
        if len(blocks) == 1 and blocks[0]['type'] == 'view':
            view = self.views[blocks[0]['view']]
            value['manual'] = bool(view.get('manual') or self.operations[view['operation']].get('on_demand'))
        return value

    def public(self):
        targets = []
        for name, (settings, _, provider, operations) in self.targets.items():
            views = []
            for key in settings.get("views", []):
                info = self.views[key]
                feature = {
                    field: info[field]
                    for field in (
                        "title",
                        "description",
                        "icon",
                        "group",
                        "manual",
                        "rows",
                        "columns",
                        "details",
                        "workflow",
                        "cards",
                        "panels",
                        "children",
                        "related",
                        "environment",
                        "filters",
                        "selection_key",
                        "refresh_interval",
                        "collection_status",
                        "exports",
                    )
                    if field in info
                }
                if provider in info.get("workflow_by_provider", {}):
                    feature["workflow"] = info["workflow_by_provider"][provider]
                if provider in info.get("group_by_provider", {}):
                    feature["group"] = info["group_by_provider"][provider]
                if info.get("selector", {}).get("operation") in operations:
                    selector = deepcopy(info["selector"])
                    schema = (
                        operations[info["operation"]]
                        .get("inputs", {})
                        .get(selector["input"], {})
                    )
                    if selector.get("all"):
                        try:
                            arguments(
                                {selector["input"]: schema},
                                {selector["input"]: selector["all"]["value"]},
                            )
                        except OperationError:
                            selector.pop("all")
                    feature["selector"] = selector
                feature.update(
                    id=key,
                    operation=info["operation"],
                    inputs=operations[info["operation"]].get("inputs", {}),
                    manual=bool(
                        info.get("manual")
                        or self.operations[info["operation"]].get("on_demand")
                    ),
                )
                feature["actions"] = [
                    dict(
                        action, inputs=operations[action["operation"]].get("inputs", {})
                    )
                    for action in info.get("actions", [])
                    if action["operation"] in operations
                ]
                views.append(feature)
            targets.append(
                {
                    "id": name,
                    "label": settings.get("label", name),
                    "provider": provider,
                    "views": views,
                    "pages": [self.page_metadata(page, provider) for page in self.target_pages[name]],
                }
            )
        return {
            "targets": targets,
            "pages": self.pages,
            "environments": self.environments,
            "batches": self.batches,
        }

    def probe(self, target_id):
        if target_id not in self.targets:
            raise OperationError("Unknown target.", 404)
        settings, state, _, _ = self.targets[target_id]
        probe = self.registry.connectors[settings["connection"]].probe
        if probe is None:
            raise OperationError(
                "This adapter does not provide a connection test.", 409
            )
        result = probe(state)
        message = result.get("message") if isinstance(result, dict) else None
        return {"ok": True, **({"message": message} if isinstance(message, str) else {})}

    def run(self, target_id, operation, params):
        from backend.auth.authorization import current_authorization
        guard = current_authorization.get()
        if guard:
            guard(target_id, operation, params)
        if target_id not in self.targets:
            raise OperationError("Unknown target.", 404)
        _, target, _, operations = self.targets[target_id]
        if operation not in operations:
            raise OperationError("Operation unavailable on this target.", 404)
        binding = operations[operation]
        inputs = arguments(binding.get("inputs", {}), params)
        token = CURRENT_TARGET.set(target_id)
        try:
            result = self.registry.executors[binding["executor"]].execute(target, binding, inputs)
            if guard:
                guard(target_id, operation, params, result)
            if 'map' in self.operations[operation]:
                import jsonata
                try:
                    result = jsonata.Jsonata(self.operations[operation]['map'], timeout=1000, stack=100, sequence=10000).evaluate(result)
                except Exception as error:
                    raise OperationError('Operation result mapping failed.', 502) from error
            return result
        finally:
            CURRENT_TARGET.reset(token)

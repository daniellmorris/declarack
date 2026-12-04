"""Resolve reusable page templates into target-bound page instances."""

from copy import deepcopy

from backend.configuration_types import mapping, named
from backend.errors import ConfigError


def walk_blocks(blocks, depth=1):
    if depth > 4:
        raise ConfigError("Page block nesting is limited to four levels.")
    if not isinstance(blocks, list):
        raise ConfigError("Page blocks must be a list.")
    for block in blocks:
        mapping(block, "page block")
        yield block
        if block.get("type") == "group":
            yield from walk_blocks(block.get("blocks", []), depth + 1)


def compose(config, registry):
    """Return internal target/view availability and explicit page instances.

    Target bindings are static configuration, never inferred from row contents or
    the browser's current environment. Internal availability is derived from pages.
    """
    if "features" in config:
        raise ConfigError("Use views and pages; features is not supported.")
    view_definitions = {**registry.views, **mapping(config.get("views", {}), "views")}
    for identifier, definition in view_definitions.items():
        named(identifier, "views")
        mapping(definition, identifier)
        if (
            not isinstance(definition.get("title"), str)
            or not definition["title"].strip()
        ):
            raise ConfigError(f"{identifier}: view requires a title.")
    defaults = {
        key: {
            "title": value["title"],
            "blocks": [
                {"id": "main", "type": "view", "view": key, "target": "$target"}
            ],
        }
        for key, value in view_definitions.items()
    }
    configured_pages = mapping(config.get("pages", {}), "pages")
    for identifier, definition in configured_pages.items():
        named(identifier, "pages")
        mapping(definition, identifier)
        for source in mapping(
            definition.get("sources", {}), identifier + " sources"
        ).values():
            mapping(source, identifier + " source")
    definitions = {**defaults, **registry.pages, **configured_pages}
    targets = deepcopy(mapping(config.get("targets"), "targets"))
    for key, settings in targets.items():
        named(key, "targets")
        mapping(settings, key)
        operations = settings.get("operations", [])
        if not isinstance(operations, list) or any(
            not isinstance(operation, str) for operation in operations
        ):
            raise ConfigError(f"{key}: operations must be operation IDs.")
    enabled = {key: [] for key in targets}
    bound_pages = {}
    page_operations = {
        key: set(value.get("operations", [])) for key, value in targets.items()
    }
    operations = {
        **registry.operations,
        **mapping(config.get("operations", {}), "operations"),
    }

    def bind(identifier, definition, target=None):
        value = deepcopy(mapping(definition, identifier))

        def visit(blocks, depth=1):
            if depth > 4:
                raise ConfigError(
                    f"{identifier}: block nesting is limited to four levels."
                )
            if not isinstance(blocks, list):
                raise ConfigError(f"{identifier}: blocks must be a list.")
            for block in blocks:
                mapping(block, identifier)
                if block.get("type") == "group":
                    visit(block.get("blocks", []), depth + 1)
                if block.get("target") == "$target":
                    if target is None:
                        raise ConfigError(
                            f"{identifier}: target-bound page requires a target."
                        )
                    block["target"] = target
                if block.get("type") == "form":
                    block.setdefault("target", target)
                    owner = block.get("target")
                    if owner not in targets:
                        raise ConfigError(
                            f"{identifier}: form block needs a configured target."
                        )
                    from backend.form_options import operations as lookup_operations
                    from backend.workflow_schema import validate_workflow

                    workflow = mapping(block.get("workflow", {}), identifier)
                    validate_workflow(workflow, identifier)
                    page_operations[owner].update(
                        action.get("operation")
                        for action in workflow.get("actions", [])
                    )
                    page_operations[owner].update(lookup_operations(workflow))
                if block.get("type") == "view":
                    block.setdefault("target", target)
                    owner, view = block.get("target"), block.get("view")
                    if owner not in targets:
                        raise ConfigError(
                            f"{identifier}: view block needs a configured target."
                        )
                    named(view, identifier)
                    if view not in enabled[owner]:
                        enabled[owner].append(view)

        visit(value.get("blocks", []))
        for source in mapping(
            value.get("sources", {}), identifier + " sources"
        ).values():
            mapping(source, identifier + " source")
            if source.get("target") == "$target":
                if target is None:
                    raise ConfigError(f"{identifier}: source requires a target.")
                source["target"] = target
            if source.get("target") in targets and operations.get(
                source.get("operation"), {}
            ).get("read_only"):
                page_operations[source["target"]].add(source["operation"])
        return value

    for target_id, settings in targets.items():
        if "features" in settings or "views" in settings:
            raise ConfigError(f"{target_id}: enable pages, not features/views.")
        pages = settings.get("pages", [])
        if (
            not isinstance(pages, list)
            or any(not isinstance(p, str) for p in pages)
            or len(pages) != len(set(pages))
        ):
            raise ConfigError(f"{target_id}: pages must be unique page IDs.")
        bound_pages[target_id] = []
        for identifier in pages:
            if identifier not in definitions:
                raise ConfigError(f"{target_id}: unknown page {identifier!r}.")
            bound_pages[target_id].append(
                (identifier, bind(identifier, definitions[identifier], target_id))
            )
    global_pages = {
        key: bind(key, value)
        for key, value in configured_pages.items()
        if not any(
            block.get("target") == "$target"
            for block in walk_blocks(value.get("blocks", []))
        )
        and not any(
            source.get("target") == "$target"
            for source in value.get("sources", {}).values()
        )
    }
    for key, settings in targets.items():
        settings["views"] = enabled[key]
        settings["_page_operations"] = sorted(page_operations[key], key=str)
    return {**config, "targets": targets}, global_pages, bound_pages

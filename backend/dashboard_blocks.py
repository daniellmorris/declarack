"""Shared grid placement and typed custom-dashboard block contracts."""

import math

from backend.configuration_types import mapping, named
from backend.errors import ConfigError
from backend.view_schema import define_fields, expression, table_settings

CHARTS = {
    "bar",
    "line",
    "area",
    "stacked_bar",
    "donut",
    "gauge",
    "progress",
    "sparkline",
}


def page_layout(value, context):
    value = mapping(value, context)
    if set(value) - {"columns", "gap"}:
        raise ConfigError(f"{context}: layout accepts columns and gap.")
    columns = value.get("columns", 12)
    if (
        type(columns) is not int
        or not 1 <= columns <= 12
        or value.get("gap", "normal") not in ("compact", "normal", "spacious")
    ):
        raise ConfigError(
            f"{context}: use 1–12 columns and compact/normal/spacious gap."
        )
    return {"columns": columns, "gap": value.get("gap", "normal")}


def blocks(
    definitions,
    layout,
    sources,
    targets,
    context,
    *,
    _ids=None,
    _depth=1,
    views=None,
    operations=None,
    _refresh=None,
):
    if not isinstance(definitions, list) or not 1 <= len(definitions) <= 64:
        raise ConfigError(f"{context}: provide 1–64 blocks.")
    if _depth > 4:
        raise ConfigError(f"{context}: block nesting is limited to four levels.")
    if _refresh is None:
        from backend.page_composition import walk_blocks

        view_ids = {
            block.get("id")
            for block in walk_blocks(definitions)
            if block.get("type") == "view"
        }
        if view_ids & sources.keys():
            raise ConfigError(
                f"{context}: view block IDs and source names must be distinct."
            )
        _refresh = view_ids | sources.keys()
    output, ids = [], set() if _ids is None else _ids
    for definition in definitions:
        block = mapping(definition, context)
        if block.get("type") == "view" and views:
            referenced = views.get(block.get("view"))
            if referenced is not None:
                block = {"title": referenced["title"], **block}
        identifier = named(block.get("id"), context)
        if identifier in ids:
            raise ConfigError(f"{context}: duplicate block ID {identifier}.")
        ids.add(identifier)
        if len(ids) > 64:
            raise ConfigError(f"{context}: at most 64 blocks including groups.")
        where = f"{context}.{identifier}"
        kind = block.get("type")
        shared = {"id", "type", "title", "sources", "layout"}
        specific = {
            "group": {"blocks"},
            "view": {"target", "view", "refresh", "inputs"},
            "form": {"target", "workflow", "refresh"},
            "metric": {"value", "caption", "tone", "target", "view", "format"},
            "table": {
                "rows",
                "columns",
                "row_id",
                "target",
                "view",
                "limit",
                "filters",
                "exports",
                "row_tone",
                "children",
            },
            "chart": {"chart", "rows", "x", "series", "limit", "min", "max", "unit"},
        }
        if (
            not isinstance(kind, str)
            or kind not in specific
            or set(block) - shared - specific[kind]
        ):
            raise ConfigError(
                f"{where}: choose view/form/metric/table/chart/group and supported block fields."
            )
        if (kind != "group" or "title" in block) and (
            not isinstance(block.get("title"), str) or not block["title"].strip()
        ):
            raise ConfigError(f"{where}: title must be non-empty text.")
        placement = mapping(block.get("layout", {}), where)
        span = placement.get("span", layout["columns"])
        if (
            set(placement)
            - (
                {"span", "min_height", "columns", "gap"}
                if kind == "group"
                else {"span", "min_height"}
            )
            or type(span) is not int
            or not 1 <= span <= layout["columns"]
        ):
            raise ConfigError(f"{where}: layout span must fit the page columns.")
        if "min_height" in placement and (
            type(placement["min_height"]) is not int
            or not 40 <= placement["min_height"] <= 2000
        ):
            raise ConfigError(f"{where}: min_height must be 40–2000 pixels.")
        dependencies = block.get("sources", list(sources))
        if (
            not isinstance(dependencies, list)
            or (not dependencies and kind not in ("view", "form", "group"))
            or any(not isinstance(s, str) or s not in sources for s in dependencies)
            or len(set(dependencies)) != len(dependencies)
        ):
            raise ConfigError(f"{where}: unknown or duplicate source dependency.")
        if kind == "group":
            inner = page_layout(
                {key: placement[key] for key in ("columns", "gap") if key in placement},
                where,
            )
            if "columns" not in placement:
                inner["columns"] = 1
            children = blocks(
                block.get("blocks"),
                inner,
                {key: sources[key] for key in dependencies},
                targets,
                where,
                _ids=ids,
                _depth=_depth + 1,
                views=views,
                operations=operations,
                _refresh=_refresh,
            )
            output.append(
                {
                    **block,
                    "sources": dependencies,
                    "layout": {**placement, **inner, "span": span},
                    "blocks": children,
                }
            )
            continue
        if kind == "form":
            owner = block.get("target")
            if owner not in targets:
                raise ConfigError(f"{where}: form needs a configured target.")
            from backend.form_options import validate_sources
            from backend.workflow_schema import validate_workflow

            workflow = mapping(block.get("workflow"), where)
            validate_workflow(workflow, where)
            lookups = validate_sources([workflow], views or {}, operations or {}, where)
            if any(operation not in targets[owner][3] for operation in lookups):
                raise ConfigError(f"{where}: unavailable form option operation.")
            actions = workflow.get("actions", [])
            if not actions:
                raise ConfigError(f"{where}: form needs at least one action.")
            allowed = targets[owner][3]
            for action in actions:
                if any(action.get(key) for key in ("back", "open", "open_result")):
                    raise ConfigError(
                        f"{where}: record navigation requires a reusable view workflow."
                    )
                if action.get("operation") not in allowed:
                    raise ConfigError(f"{where}: unavailable form operation.")
            refresh = block.get("refresh", [])
            if not isinstance(refresh, list) or any(
                key not in sources and key not in _refresh for key in refresh
            ):
                raise ConfigError(f"{where}: refresh must name page sources.")
            output.append(
                {
                    **block,
                    "workflow": {
                        **workflow,
                        "actions": [
                            dict(
                                action,
                                inputs=allowed[action["operation"]].get("inputs", {}),
                            )
                            for action in actions
                        ],
                    },
                    "layout": {"span": span, **placement},
                    "sources": dependencies,
                }
            )
            continue
        if kind == "view":
            owner, reference = block.get("target"), block.get("view")
            if owner not in targets or reference not in targets[owner][0].get(
                "views", []
            ):
                raise ConfigError(
                    f"{where}: view must be enabled for its configured target."
                )
            refresh = block.get("refresh", [])
            if not isinstance(refresh, list) or any(
                name not in sources and name not in _refresh for name in refresh
            ):
                raise ConfigError(f"{where}: refresh must name page sources.")
            if not isinstance(block.get("inputs", {}), dict):
                raise ConfigError(f"{where}: view inputs must be a mapping.")
            from backend.errors import OperationError
            from backend.input_schema import arguments

            binding = targets[owner][3][views[reference]["operation"]]
            supplied = block.get("inputs", {})
            schema = binding.get("inputs", {})
            try:
                arguments(
                    {
                        key: {**value, "required": False}
                        for key, value in schema.items()
                    },
                    supplied,
                )
            except OperationError as error:
                raise ConfigError(f"{where}: invalid view inputs: {error}") from error
            output.append(
                {
                    **block,
                    "layout": {"span": span, **placement},
                    "sources": dependencies,
                }
            )
            continue
        target, feature = block.get("target"), block.get("view")
        if target is not None or feature is not None:
            if (
                not isinstance(target, str)
                or target not in targets
                or not isinstance(feature, str)
                or feature not in targets[target][0].get("views", [])
            ):
                raise ConfigError(
                    f"{where}: link target/feature must be enabled together."
                )
        if kind == "metric":
            if "format" in block:
                from backend.presentation_schema import value_format

                value_format(block["format"], where)
            for key in ("value", "caption", "tone"):
                if key == "value" or key in block:
                    expression(block.get(key), where)
        if kind in ("chart", "table"):
            expression(block.get("rows"), where)
            limit, maximum = (100, 200) if kind == "chart" else (8, 100)
            if (
                type(block.get("limit", limit)) is not int
                or not 1 <= block.get("limit", limit) <= maximum
            ):
                raise ConfigError(f"{where}: invalid data limit (1–{maximum}).")
            block = {**block, "limit": block.get("limit", limit)}
        if kind == "table":
            table_settings(block, where)
            define_fields(block.get("columns"), where)
            if not block["columns"]:
                raise ConfigError(f"{where}: table needs columns.")
            if "row_id" in block and not isinstance(block["row_id"], str):
                raise ConfigError(f"{where}: row_id must be text.")
            if feature and not block.get("row_id"):
                raise ConfigError(f"{where}: linked table needs row_id.")
            if "children" in block:
                if not isinstance(block.get("row_id"), str) or not block["row_id"]:
                    raise ConfigError(f"{where}: expandable tables need row_id.")
                child = mapping(block["children"], where)
                if set(child) - {
                    "title",
                    "rows",
                    "columns",
                    "row_tone",
                    "row_id",
                    "limit",
                    "identity",
                    "expand_label",
                }:
                    raise ConfigError(
                        f"{where}: cached children accept table presentation only, not operations or nested children."
                    )
                if (
                    not isinstance(child.get("title"), str)
                    or not child["title"].strip()
                ):
                    raise ConfigError(f"{where}: children need a title.")
                expression(child.get("rows"), where)
                for key in ("identity",):
                    if key in child:
                        expression(child[key], where)
                for key in ("expand_label", "row_id"):
                    if key in child and (
                        not isinstance(child[key], str) or not child[key]
                    ):
                        raise ConfigError(f"{where}: invalid child {key}.")
                define_fields(child.get("columns"), where)
                if not child["columns"] or any(
                    set(column)
                    - {
                        "label",
                        "value",
                        "sort_value",
                        "tone",
                        "badges",
                        "truncate",
                        "format",
                    }
                    for column in child["columns"]
                ):
                    raise ConfigError(
                        f"{where}: cached child columns support values and presentation, not resource links."
                    )
                for column in child["columns"]:
                    for key in ("value", "sort_value", "tone"):
                        if key in column:
                            expression(column[key], where)
                table_settings(child, where)
                if (
                    type(child.get("limit", 10)) is not int
                    or not 1 <= child.get("limit", 10) <= 100
                ):
                    raise ConfigError(f"{where}: child table limit must be 1–100.")
                block = {
                    **block,
                    "children": {**child, "limit": child.get("limit", 10)},
                }
        if kind == "chart":
            chart = block.get("chart")
            if not isinstance(chart, str) or chart not in CHARTS:
                raise ConfigError(f"{where}: unknown chart variant.")
            expression(block.get("x"), where)
            series = block.get("series")
            if not isinstance(series, list) or not 1 <= len(series) <= 8:
                raise ConfigError(f"{where}: charts need 1–8 series.")
            for item in series:
                item = mapping(item, where)
                if (
                    set(item) - {"label", "value"}
                    or not isinstance(item.get("label"), str)
                    or not item["label"].strip()
                ):
                    raise ConfigError(f"{where}: invalid chart series.")
                expression(item.get("value"), where)
            if (
                chart in ("donut", "gauge", "progress", "sparkline")
                and len(series) != 1
            ):
                raise ConfigError(f"{where}: this chart needs exactly one series.")
            if (
                not isinstance(block.get("unit", ""), str)
                or len(block.get("unit", "")) > 32
            ):
                raise ConfigError(f"{where}: invalid chart unit.")
            for bound in ("min", "max"):
                if bound in block and (
                    chart not in ("gauge", "progress")
                    or type(block[bound]) not in (int, float)
                    or not math.isfinite(block[bound])
                ):
                    raise ConfigError(
                        f"{where}: finite min/max apply only to gauge/progress."
                    )
            if chart in ("gauge", "progress") and block.get("max", 100) <= block.get(
                "min", 0
            ):
                raise ConfigError(f"{where}: max must exceed min.")
        output.append(
            {**block, "sources": dependencies, "layout": {**placement, "span": span}}
        )
    return output

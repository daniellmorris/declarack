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


def blocks(definitions, layout, sources, targets, context, *, _ids=None, _depth=1):
    if not isinstance(definitions, list) or not 1 <= len(definitions) <= 64:
        raise ConfigError(f"{context}: provide 1–64 blocks.")
    if _depth > 4:
        raise ConfigError(f"{context}: block nesting is limited to four levels.")
    output, ids = [], set() if _ids is None else _ids
    for definition in definitions:
        block = mapping(definition, context)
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
            "metric": {"value", "caption", "tone", "target", "feature", "format"},
            "table": {
                "rows",
                "columns",
                "row_id",
                "target",
                "feature",
                "limit",
                "filters",
                "row_tone",
            },
            "chart": {"chart", "rows", "x", "series", "limit", "min", "max", "unit"},
        }
        if (
            not isinstance(kind, str)
            or kind not in specific
            or set(block) - shared - specific[kind]
        ):
            raise ConfigError(
                f"{where}: choose metric/table/chart/group and supported block fields."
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
            or not dependencies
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
        target, feature = block.get("target"), block.get("feature")
        if target is not None or feature is not None:
            if (
                not isinstance(target, str)
                or target not in targets
                or not isinstance(feature, str)
                or feature not in targets[target][0].get("features", [])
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

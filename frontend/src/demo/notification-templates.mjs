// Preview simulation only. Production validation and rendering run in Python.
import seed from "./seed.json" with { type: "json" };
import { fail } from "./state.mjs";
export const templateContract = seed.notification_templates;
function validate(value) {
  if (!value || typeof value !== "object" || Array.isArray(value))
    fail("Template must be a mapping.");
  for (const [field, text] of Object.entries(value)) {
    if (!Object.hasOwn(templateContract.limits, field))
      fail("Only title and body templates are supported.");
    if (
      typeof text !== "string" ||
      !text.trim() ||
      [...text].length > templateContract.limits[field] ||
      text.includes("\0")
    )
      fail("Provide a nonempty template within its character limit.");
    const parts = text.match(/\{\{|\}\}|\{[a-z_]+\}|[^{}]+/g) || [];
    if (
      parts.join("") !== text ||
      parts.some(
        (part) =>
          part.startsWith("{") &&
          part !== "{{" &&
          !Object.hasOwn(templateContract.variables, part.slice(1, -1)),
      )
    )
      fail(
        "Use supported {variable} placeholders; formatting, conversions and expressions are not supported.",
      );
  }
  return value;
}
export function previewNotification(config, body) {
  const state = body.state ?? "failing";
  if (!["failing", "healthy"].includes(state))
    fail("Preview state must be failing or healthy.");
  const check =
    body.check == null
      ? {
          id: "example-check",
          title: "Example service",
          target: "example-target",
        }
      : config.checks?.[body.check] && {
          id: body.check,
          ...config.checks[body.check],
        };
  if (!check) fail("Unknown active check for preview.", 404);
  const raw = body.defaults ?? config.notification_defaults ?? {};
  if (!raw || typeof raw !== "object" || Array.isArray(raw))
    fail("notification_defaults must be a mapping.");
  const { base_url = "", ...texts } = raw;
  if (typeof base_url !== "string" || [...base_url].length > 2048)
    fail("Invalid Declarack URL.");
  if (base_url) {
    let url;
    try {
      url = new URL(base_url);
    } catch {
      fail("Invalid Declarack URL.");
    }
    if (
      !["http:", "https:"].includes(url.protocol) ||
      !url.hostname ||
      url.username ||
      url.password ||
      base_url.split("://")[1]?.split("/")[0].includes("@") ||
      url.search ||
      url.hash ||
      /[\s?#\\\x00-\x1f\x7f]/.test(base_url)
    )
      fail("Invalid Declarack URL.");
  }
  const selected = {
    ...templateContract.defaults,
    ...validate(texts),
    base_url: base_url.replace(/\/+$/, ""),
  };
  const override = validate(body.template ?? check.notification_template ?? {});
  const values = {
    check_id: check.id,
    check_title: check.title || check.id,
    target: check.target,
    target_label: config.targets?.[check.target]?.label || check.target,
    state,
    event: state === "healthy" ? "recovered" : "failing",
    checked_at: "2026-01-01T12:00:00Z",
    duration_ms: 125,
    failure_count: state === "failing" ? 3 : 0,
    success_count: state === "healthy" ? 2 : 0,
    check_url: selected.base_url
      ? selected.base_url + "/#/~checks/" + encodeURIComponent(check.id)
      : "",
  };
  const effective = { ...selected, ...override },
    result = {};
  for (const [field, limit] of Object.entries(templateContract.limits)) {
    let rendered = "",
      remaining = limit;
    for (const part of effective[field].matchAll(
      /\{\{|\}\}|\{([a-z_]+)\}|[^{}]+/g,
    )) {
      const text = part[1]
        ? String(values[part[1]])
        : part[0] === "{{"
          ? "{"
          : part[0] === "}}"
            ? "}"
            : part[0];
      for (const character of text) {
        if (!remaining) break;
        rendered += character;
        remaining--;
      }
      if (!remaining) break;
    }
    result[field] = rendered;
  }
  return { ...result, variables: values, sample: true };
}

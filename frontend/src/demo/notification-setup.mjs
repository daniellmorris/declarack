import seed from "./seed.json" with { type: "json" };
import { clone, configuration, parse, stringify, fail } from "./state.mjs";
export function notificationSetup(state, body, metadata) {
  const config = configuration(state.files),
    forms = { ...seed.configuration_forms, ...config.configuration_forms };
  const selector = clone(forms["notifications-select"]);
  for (const field of selector.fields)
    if (field.key === "template")
      field.choices = {
        "": "Choose…",
        ...Object.fromEntries(
          Object.entries(forms)
            .filter(([, form]) => form.purpose === "notification")
            .map(([id, form]) => [id, form.title]),
        ),
      };
  const common = {
    ...metadata,
    form: selector,
    entry: { revision: metadata.revision },
    creating: true,
  };
  if (!body.template) return common;
  const template = forms[body.template];
  if (template?.purpose !== "notification")
    fail("Choose a notification service.");
  const form = clone(forms["notifications-edit"]);
  form.title = template.title;
  Object.assign(form.defaults, template.defaults);
  form.fields.push(
    ...template.fields.map((field) => ({
      ...clone(field),
      section: "service",
    })),
  );
  for (const action of form.actions)
    if (action.operation === "review")
      action.map.profile =
        "form.($merge([" +
        template.profile +
        ', {"label":label,"enabled":enabled}]))';
  return {
    ...common,
    form,
    description: template.description,
    documentation: template.documentation,
    entry: { revision: metadata.revision, path: "45-notifications.yaml" },
  };
}
export async function notificationSetupReview(state, body, revision, review) {
  if (body.revision !== revision)
    fail("Configuration changed. Reopen destination setup.", 409);
  const config = configuration(state.files);
  if (!body.create || config.notifications?.[body.id])
    fail("Destination ID already exists or is invalid.", 409);
  const source = state.files.find((file) => file.path === body.path),
    document = source ? parse(source.yaml) : {};
  document.notifications = {
    ...document.notifications,
    [body.id]: body.profile,
  };
  const draft = {
    revision,
    path: body.path,
    existing: Boolean(source),
    yaml: stringify(document),
  };
  return {
    draft,
    review: await review(state, draft),
    changes: {
      before: null,
      after: {
        id: body.id,
        label: body.profile.label,
        provider: body.profile.provider,
        enabled: body.profile.enabled,
        url: body.profile.url.file
          ? { file: body.profile.url.file }
          : { value: "[credential-bearing URL hidden]" },
      },
      warnings: [
        "Browser simulation only. No credentials are validated and no messages are sent. Do not enter real credentials.",
      ],
    },
  };
}

# Notifications

Declarack sends notifications directly through the bundled Apprise Python library.
No Apprise account, gateway, additional container or message broker is required.
Provider credentials are still required by the destination service. Use any service
URL accepted by the installed Apprise version; see the
[provider instructions](https://appriseit.com/services/). Provider-specific network
access, accounts and optional platform dependencies remain prerequisites. Desktop
notification transports that require a desktop session are not generally usable
inside a headless controller container.

## What is a destination URL?

Apprise is already included inside Declarack's controller. You do not install
another application, host an Apprise server or create an Apprise account.
A **destination URL** combines the chosen service, credentials and recipient in
Apprise's format. It is configuration text, not an Apprise server address or a
page to open in your browser. Your existing chat or email provider receives the
messages directly from Declarack.

For example, choose one of these services:

| Service | Details to obtain | Destination URL template |
| --- | --- | --- |
| Telegram | Create a bot through BotFather, message it, then obtain your chat ID. | `tgram://BOT_TOKEN/CHAT_ID` |
| Discord | Create a channel webhook; its copied link contains the webhook ID and token. | `discord://WEBHOOK_ID/WEBHOOK_TOKEN` |
| Email | Get your existing provider's SMTP host and login/app password, sender and recipient. You do not host a mail server. | `mailtos://USERNAME:PASSWORD@smtp.example.com/recipient@example.com?from=sender@example.com` |

These are templates with placeholders, not working credentials. Replace the
uppercase fields and example addresses with your details. URL-encode special
characters in credentials, such as `%40` for `@`, and keep the completed URL
private. See the official setup instructions for
[Telegram](https://appriseit.com/services/telegram/),
[Discord](https://appriseit.com/services/discord/), and
[email](https://appriseit.com/services/email/) for obtaining credentials and
provider-specific settings.

## First-time setup

1. Choose a service and obtain its credentials and recipient details.
2. Open **Settings → Notifications → Set up destination**. Choose a service, enter
   an ID such as `my-phone`, give it a name, and fill in its guided fields. Use
   **Other service / Apprise URL** for advanced transports/options. The mounted
   file option is optional; use it only if a secret file is already mounted into
   the controller and contains that URL.
3. Select **Review destination**, save the reviewed configuration, then
   **Activate saved changes**. Validation checks URL syntax; it does not send a message.
4. Select **Send test to active destination** and check delivery history for
   **sent**. This sends a real message using the activated credentials.
5. When the test shows **sent**, select **Choose which checks send alerts**. The
   tested destination is selected in **Check routing → By destination**. Select
   the checks to add, review and save the routing together, then choose
   **Activate saved changes**.

Saving and activation are separate. A working test confirms the destination;
it does not automatically assign it to checks. Alerts begin on future failure
and recovery transitions after routing is activated.

## Destinations and check routing

Open **Settings → Notifications** to create a named destination, enter its Apprise
URL or choose a mounted URL file, and **Validate & review destination**. Save the
reviewed configuration, then **Activate saved changes** separately. Tests always
send to the active destination, rather than an unsaved or unactivated draft.
**Send test to active destination** queues a real message and shows its result in
delivery history. Tests do not change health-check counters or alarm state.
Delivery history shows the active destination's display name when available.
The **Recovered** event records a check returning to healthy after a failure.

Under **Check routing → By destination**, choose one destination and select one
or more checks. Filter by name, target ID, or check ID, and select all matching
unrouted checks at once. Switching destinations keeps each destination’s
selections until you clear them or leave the page. Existing destinations
remain assigned, and checks that already route to the selected destination are
marked accordingly. Review the selected changes together, including a diff for
each affected YAML document. For a check split across files, the edit goes to
the document supplying its effective `notify` list, or to the last document
defining that check if it has no list yet. Saving creates one pending revision
even when the checks span multiple documents. Activate the revision to start
using the routes. If another session saves while you are reviewing, use
**Refresh and review again** to keep the selected checks that still need the
route. Review the refreshed diff before saving.

Use **By check** to edit one check’s full destination list or remove a route.
Remove references before deleting a destination. Disabling a destination
temporarily suppresses delivery while retaining its routing. Destinations and
routes are installation-wide administrator settings.

```yaml
notifications:
  operations:
    label: Operations alerts
    provider: apprise
    url:
      file: /run/secrets/operations_apprise_url
    enabled: true
checks:
  docker:
    title: Docker connection
    target: host
    every: 60s
    failure_threshold: 3
    recovery_threshold: 2
    notify: [operations]
```

The shared **Failure and recovery notifications** snippet includes a runnable
configuration with its documented prerequisite fragments. This fragment assumes
an existing `host` target. The mounted file contains one
Apprise service URL, such as `discord://WEBHOOK_ID/WEBHOOK_TOKEN`. Instead of `file`,
`url: {value: 'SERVICE_URL'}` stores the URL directly in configuration. Inline URLs
may contain passwords or tokens: they persist in database revisions, source
history, exports and optional write-back files. Mounted references keep the URL
contents external. Mount the file into the controller and protect its contents.
Apprise is BSD 2-Clause licensed; its license is included with the installed package.

Provider message footers are hidden by default, including Slack's “Apprise” footer.
For providers supporting the `footer` URL option, append `?footer=yes` (or
`&footer=yes` after existing query options) to explicitly enable it. An explicit
`footer` setting is preserved. This does not change the sender name configured
in Slack or another destination service.

A destination accepts `label`, `provider` (default `apprise`), `url` with exactly one
`file` or `value`, and `enabled` (default true). At most 128 destinations and 32
unique destinations per check can be configured. Each destination contains one
service URL; configure several destinations for independent routing and retries.
Inline URLs are parsed when validating configuration; mounted files are read and
validated at delivery, allowing external secret rotation without configuration edits.

## Message templates

**Settings → Notifications → Message templates** edits installation defaults or
an individual check's title/body overrides. Blank check fields inherit their
corresponding installation default. Use **Preview message (no send)** to render
failure or recovery text with sample values, then **Validate & review template**,
save and activate separately. Preview never queues a message, changes a check,
or reads provider credentials. The normal destination test remains a fixed
connectivity test; it does not send a draft template.

```yaml
notification_defaults:
  title: "{check_title}: {event}"
  body: |
    Target: {target_label} ({target})
    State: {state}
    Checked: {checked_at}
    Probe duration: {duration_ms}ms
    {check_url}
  base_url: https://declarack.example.com
checks:
  docker:
    # Keep the existing target, schedule and routing settings.
    notification_template:
      title: "Infrastructure: {check_title} {event}"
```

This fragment assumes an existing `docker` check. Set `base_url` to your existing
Declarack address to populate `{check_url}`, or leave it empty for an empty link.
HTTP and HTTPS addresses with an optional path prefix are accepted; credentials,
query strings and fragments are not. This setting does not host another server.
Absent configuration preserves the built-in messages. **Use built-in text** loads
the original title/body into a draft; it preserves the URL field.

| Placeholder | Meaning |
| --- | --- |
| `{check_id}` / `{check_title}` | Stable check ID / display name |
| `{target}` / `{target_label}` | Target ID / display name |
| `{state}` | `failing` or `healthy` |
| `{event}` | `failing` or `recovered` |
| `{checked_at}` | Result timestamp in UTC, ISO 8601 |
| `{duration_ms}` | Current probe execution time in milliseconds, **not outage duration** |
| `{failure_count}` / `{success_count}` | Consecutive failure / success counters |
| `{check_url}` | Declarack check-details link, or empty without a base URL |

Only the listed flat placeholders are supported. Write `{{` and `}}` for literal
braces. Templates are plain text, without code, expressions, attribute access or
formatting/conversion directives. Unsupported placeholders and malformed braces
are rejected before activation. Probe errors, raw upstream responses, credentials
and operation inputs are deliberately unavailable. Preview uses a fixed sample
UTC timestamp, a 125ms probe and sample counters; it is not a live result.

Template source and rendered messages are limited to 240 title characters and
4,000 body characters. Substitutions that exceed output limits are truncated.
Do not put credentials or private configuration directly into template text:
configuration history/exports retain the source and delivery history retains the
rendered message. Delivery history's **Message** disclosure shows the actual
queued title/body.

Messages are rendered once when the alert is queued. Retries keep that text even
if templates are subsequently edited; new alerts use the activated templates.
Changing templates or the Declarack URL does not reset check state, counters,
schedules or health revisions. Per-destination templates and automatic failure
actions are not implemented.

## Alert and delivery behavior

- Only transitions into `failing` and from `failing` to `healthy` send alerts, after
  the configured failure/recovery thresholds. Initial healthy samples, repeated
  samples, pause/resume actions and disabled checks do not send alerts.
- Alert records commit in the same transaction as their check transition. By default they
  contain the check title, target and alarm state; raw probe errors and upstream
  responses are omitted to reduce accidental secret disclosure.
- Changing only routing preserves health counters, state and check revision.
  Changing a health definition resets its state under the existing check contract.
- Four independent delivery workers run separately from the eight check workers.
  Each send uses an isolated process with a 35-second deadline. There is no
  unbounded executor submission queue or provider-thread accumulation.
- Failures retry up to five total attempts, with delays of 30, 60, 120 and 240
  seconds. Failed tests use the same delivery path. Provider errors are deliberately
  generic in history, and provider logs are suppressed to protect credential URLs.
- Queued messages for destinations removed, disabled or changed, or checks with
  their route removed before an attempt
  are cancelled. A delivery already in progress may complete using its snapshot.
- Pending/in-flight deliveries are capped at 1,024. A test returns HTTP 409 when
  full. An alarm at capacity records a failed delivery rather than rolling back
  its health result. The latest 1,000 terminal deliveries are retained, and the UI
  shows the latest 100 records. These limits are installation-wide.
- The existing SQLite or PostgreSQL database persists the outbox and history.
  Restart requeues interrupted sends; an abandoned in-flight claim also becomes
  eligible after 90 seconds. Delivery is **at least once**: a crash after
  upstream acceptance but before recording success can produce a duplicate.
  Events are deduplicated in the local outbox; external providers do not share a
  universal idempotency contract. Independent destinations may deliver out of order.

Like scheduled checks, notifications support one active controller with a local
scheduler lease, not distributed replicas. Persist the database and mounted secret
files. Unroutable/disabled destinations are not backfilled when later enabled.
Maintenance windows, acknowledgments, escalation rules and periodic reminders are
not implemented.

## API

All endpoints require an administrator session; writes require the normal CSRF
and action headers.

- `GET /api/v1/settings/notifications`: saved configuration, owners and check routes.
- `POST /api/v1/settings/notifications/review`: review a destination draft.
- `POST /api/v1/settings/notifications/routing/review`: review a check's `notify` list.
- `GET /api/v1/notifications`: active destination names and latest 100 deliveries;
  destination URLs and secret-file paths are excluded.
- `POST /api/v1/notifications/preview`: render sample title/body with optional draft
  defaults, check override and failure/recovery state; sends nothing.
- `POST /api/v1/settings/notifications/templates/review`: review installation defaults
  (omit `check`) or a named check override, using the current source revision.
- `POST /api/v1/notifications/<id>/test`: queue a test to an enabled active destination.

Save reviewed drafts through `/api/v1/settings/changes/save` with their digest,
then activate through the normal revision-checked configuration workflow.

## Configurable service forms

![Configuration-defined Slack setup form with destination identity and masked webhook token fields.](site/assets/screenshots/notification-setup.jpg)

This disposable fixture uses invented token values and sends no message.

Use **Settings → Notifications → Set up destination** for guided creation. The
current forms cover Slack incoming webhooks, Discord webhooks, Telegram bots,
SMTP email and ntfy topics. **Other service / Apprise URL** accepts any URL
supported by the installed Apprise library; **Mounted URL secret file** saves only
a reference to an existing mounted file. Guided coverage is five service-specific
forms, not a claim that every Apprise transport has a dedicated form.

Each form includes provider instructions, typed inputs and an upstream setup link.
The form constructs the URL, including URL-encoding SMTP credentials and addresses.
Review validates the complete destination/configuration without sending a message.
The visible summary hides inline URL contents; the underlying saved document,
revision history and exports still contain entered credentials. Password fields
and a masked summary are not encryption. Use mounted secret references when URL
contents should remain outside configuration storage.

Save, activate, then return to Notifications and select the new destination to
**Send test to active destination**. This sends a real message; inspect delivery
history for its result. Creation does not assign the destination to any check.
Route it through Check routing or select it in the check form, review/save and
activate that routing too. Existing destinations remain editable as URLs or
mounted references; service credentials are not reverse-parsed into a guided form.

Service fields, defaults, descriptions, instructions links and URL mappings are
adapter-owned YAML in `backend/adapters/apprise/forms.yaml`. Shared identity and
review/save/activation workflows live in `backend/configuration/forms.yaml`.
Adapters list these files under `configuration_forms` in their manifests.
Installation YAML can override a same-ID form or add a service form:

```yaml
configuration_forms:
  company-alerts:
    purpose: notification
    title: Company alerts
    description: Use the preconfigured company ntfy server and your private topic.
    documentation: https://appriseit.com/services/ntfy/
    fields:
      - key: topic
        label: Private topic
        type: password
        required: true
        pattern: '^[A-Za-z0-9_-]{1,64}$'
    profile: '{"provider":"apprise","url":{"value":"ntfys://alerts.example.com/" & topic}}'
```

Replace the example hostname before use. A service form's `profile` is JSONata
against normalized form values; it returns `provider` and `url`. The shared editor
adds `label` and `enabled`. Service field keys must not collide with the shared
`id`, `label`, `path` and `enabled` controls. No React branch or new delivery adapter
is needed for another service accepted by Apprise. Complex authentication modes
and provider-specific options remain available through the full URL form.

The supported base IDs are `notifications-select`, `notifications-edit`,
`checks-select` and `checks-edit`. Replacing a base form requires its complete
workflow definition and the original review/digest/revision bindings. Defining a
new form alone does not add an arbitrary settings route. All these setup endpoints
remain administrator-only. See the [generated endpoint catalog](site/api/endpoints.md).

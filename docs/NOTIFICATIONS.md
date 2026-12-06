# Notifications

Declarack sends notifications directly through the bundled Apprise Python library.
No Apprise account, gateway, additional container or message broker is required.
Provider credentials are still required by the destination service. Use any service
URL accepted by the installed Apprise version; see the
[provider instructions](https://appriseit.com/services/). Provider-specific network
access, accounts and optional platform dependencies remain prerequisites. Desktop
notification transports that require a desktop session are not generally usable
inside a headless controller container.

## Destinations and check routing

Open **Settings → Notifications** to create a named destination, enter its Apprise
URL or choose a mounted URL file, and **Validate & review destination**. Save the
reviewed configuration, then **Activate configuration** separately. Tests always
send to the active destination, rather than an unsaved or unactivated draft.
**Send test to active destination** queues a real message and shows its result in
delivery history. Tests do not change health-check counters or alarm state.

Use **Check routing** to select destinations for a check, review and save routing,
then activate. Remove references before deleting a destination. Disabling a
destination temporarily suppresses delivery while retaining its routing.
Destinations and routes are installation-wide administrator settings.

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

A destination accepts `label`, `provider` (default `apprise`), `url` with exactly one
`file` or `value`, and `enabled` (default true). At most 128 destinations and 32
unique destinations per check can be configured. Each destination contains one
service URL; configure several destinations for independent routing and retries.
Inline URLs are parsed when validating configuration; mounted files are read and
validated at delivery, allowing external secret rotation without configuration edits.

## Alert and delivery behavior

- Only transitions into `failing` and from `failing` to `healthy` send alerts, after
  the configured failure/recovery thresholds. Initial healthy samples, repeated
  samples, pause/resume actions and disabled checks do not send alerts.
- Alert records commit in the same transaction as their check transition. They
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
- `POST /api/v1/notifications/<id>/test`: queue a test to an enabled active destination.

Save reviewed drafts through `/api/v1/settings/changes/save` with their digest,
then activate through the normal revision-checked configuration workflow.

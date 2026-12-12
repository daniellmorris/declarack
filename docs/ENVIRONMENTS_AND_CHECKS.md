# Targets, environments, and persisted checks

A **target** is a connection with its enabled interactive views. An
**environment** groups targets and optionally links to custom pages. A target can
belong to several environments or none. Environment membership does not grant or
restrict execution permissions.

Without an `environments` section, each target is presented as its own environment
alongside the reserved `root` (Home) environment. An explicit `environments: {}`
leaves only root. Root never implicitly includes targets.
The installation-wide **Targets** page lists all connections. Root navigation
controls links to **Targets**, **Settings**, **Checks**, **Operations** and the
environment directory. Other environments place their own pages and fleet tools.

```yaml
targets:
  host:
    connection: docker_socket
    socket: /var/run/docker.sock
    pages: [containers, images, volumes]
  public_api:
    connection: http
    base_url: https://status.example.com
    pages: []

environments:
  local:
    label: Local infrastructure
    targets: [host]
    # pages: [operations]  # Optional IDs of existing custom pages.

operations:
  website.health:
    check_safe: true
    bindings:
      http:
        executor: http.request
        path: /health

checks:
  docker:
    title: Docker connection
    target: host
    every: 60s
    failure_threshold: 3
    recovery_threshold: 2
  public-api:
    title: Public API readiness
    target: public_api
    operation: website.health
    healthy: 'status = "ok"'
    every: 30s
    failure_threshold: 2
    recovery_threshold: 1
    enabled: true
```

The public API target is ungrouped and enables no visible views, but checks can
still use it. Environment groups keep their targets' views; they cannot define
or override views themselves. Grouped pages reference existing custom pages.

## Where checks are stored

**Definitions use the system YAML schema**, retained as logical documents in saved
and active database configuration revisions. Create/edit checks through the guided
Checks forms or Settings YAML editor, review and save, then activate. Export the
documents or back up the database using the normal configuration workflow.

**Runtime monitoring state lives in the shared database**: `/data/state.sqlite`
by default, or configured PostgreSQL. It stores current state, consecutive result
counters, last collection/success, next due time, operator pauses and recent results.
Persist the database to retain both configuration revisions and monitoring state;
they use separate stores with different purposes.
See [storage setup and legacy import](STORAGE.md).

The scheduler runs in the backend, even when no browser is open. Each check is
scheduled again from completion time. A missed interval during downtime is not
replayed; an overdue check runs after restart. Up to eight different checks run
concurrently, sharing the limit with manual runs. A check never overlaps itself.
When all workers are busy, due checks remain due and are retried on the next
scheduler scan; the scheduler does not build an unbounded task queue. Slow probes
occupy only their own worker, though eight slow probes can still delay other checks.
Adapter transport and command timeouts still apply; there is no per-check timeout
override or cron syntax. Shutdown stops dispatching new probes and retains the
scheduler lease until active probes finish.
JSONata evaluation has a 1-second evaluation guard, stack depth 100, and sequence
limit 10,000; these are interpreter guards, not process isolation.

Only one scheduler acquires the filesystem lock in a shared data directory.
**Deploy one Declarack replica for monitoring in this version.** Separate data
volumes create independent schedulers; SQLite and a file lock are not a distributed
coordination service. Use a local persistent filesystem with working file locks.

## Check behavior and limits

- Omit `operation` for an adapter connection probe. This tests connectivity, not
  overall workload health. The HTTP probe tolerates many non-server-error HTTP
  responses; use an explicit health operation when response content matters.
- An operation check executes a compatible inventory/detail read, or a custom
  operation explicitly marked `check_safe: true`. This is an administrator's
  assertion about custom operation behavior, not a sandbox. Do not mark modifying
  commands safe. Non-GET/HEAD HTTP/Docker bindings cannot be scheduled.
- Checks do not need the operation's view enabled on the target. This does not
  enable that operation in the general target operation API.
- `inputs` uses the operation's existing input schema. `healthy` is JSONata evaluated
  directly against the operation result. It must return a boolean. Omission means
  a successful operation is healthy. Errors, missing/non-boolean results, and
  evaluation failures count as failed results.
- `every` accepts integer seconds or an integer duration ending in `s`, `m`, or `h`;
  minimum 10 seconds, maximum 24 hours. It defaults to 60 seconds.
- Failure/recovery thresholds are consecutive results, each 1–100 (default 1).
  Counters reset on the opposite result. The initial state is `unknown`; it changes
  only after the corresponding threshold is reached. A prior healthy state can
  remain healthy while failures are still below threshold; the latest result and
  failure counter remain visible.
- `enabled: false` disables the check through configuration. Operator Pause/Resume
  is persisted separately. Paused/disabled checks cannot be run manually. A run
  already in flight may finish when Pause is pressed.
- Check or target definition changes reset the current evaluation state and due
  time. Runtime pause remains. Previous history remains visible. Removed checks
  are no longer scheduled; stale in-flight results from changed/removed checks are
  discarded.
- At most 256 checks; at most 100 results per check and 25,600 results globally.
  Operation response bodies are not stored in monitoring history.

## Alarms and the UI

**Checks** shows current alarm state, latest result, last success, schedule, and
consecutive result counts. Select a check for its dedicated history page. **Run
now**, **Pause**, and **Resume** use authenticated action endpoints. The page
refreshes state every 10 seconds without triggering extra check executions.
**Run now** returns HTTP 409 if that check is already running or all eight workers
are busy; retry after a worker becomes available. Busy admission is not a failed
probe and does not change check history or failure counters.

A transition into `failing` records an alarm; a transition into `healthy` records
recovery. Add a check's `notify` list and configure named destinations in
**Settings → Notifications** to send threshold alerts and recovery messages through
Apprise. Delivery runs independently with persistent retries and bounded history.
See [notifications](NOTIFICATIONS.md) for setup, credentials and delivery guarantees.
Maintenance windows, acknowledgments and uptime percentages remain future
extensions. Explicit anonymous configuration can publish selected check status and
history; it is not a dedicated incident/status-page product.

API endpoints:

- `GET /api/v1/checks`: configured checks and persisted status.
- `GET /api/v1/checks/<id>`: status plus up to 100 recent results.
- `POST /api/v1/checks/<id>/run`: run now and persist its result.
- `POST /api/v1/checks/<id>/pause` and `/resume`: persist an operator pause.

Writes require the usual authentication and `X-Declarack-Action: 1` header.
The real lab includes grouped environments and manager/Grafana connection checks.
Copy `examples/multi-environment/optional/checks.yaml` into its runtime config folder
for a JSONata Grafana database check using an additional ungrouped target.

Custom pages can be global, environment-only, or both: see [page placement](CUSTOM_PAGES.md#global-and-environment-placement). Environment `pages` and `batches` lists place tools in selected groups; `root` controls Home and installation-wide navigation.

## Guided check setup

![Check configuration form with schedule, thresholds, notification routing and review/test actions.](site/assets/screenshots/check-setup.jpg)

The synthetic capture illustrates the shared form renderer. Changing fields creates
only a draft; the active scheduler changes after review, save and activation.

Administrators can use **Checks → Create check**, or **Edit check** on an existing
check. Choose an existing target and either a connection test or an eligible read
operation. Operation inputs become typed controls using that binding's input
schema: choices, booleans, integers, text, and JSON objects/lists. The interval,
failure/recovery thresholds, enable switch and notification destinations share
the same configurable workflow renderer used for resource forms.

**Test probe now** validates and executes the draft once. It does not save, record
history, change alarm state or send notifications. **Review check** validates the
whole merged configuration and shows the check changes. **Save configuration**
requires that exact reviewed draft. **Activate configuration** separately applies
all saved configuration changes, including any unrelated pending changes.

Existing checks are edited in their owning document; custom notification templates
are retained. Definitions split across multiple documents must first be
consolidated in the YAML editor. Change a check's target or operation through the
YAML editor; the guided editor keeps those choices fixed for an existing check.
Read-only/anonymous status access does not grant configuration access.

HTTP targets offer `checks.http-response` (GET with text response) and
`checks.http-json` (GET with JSON response). Both request `/` relative to the
configured base URL; define a custom `check_safe: true` operation for other paths
or queries. HTTP errors fail the probe. The default `healthy: 'true'` accepts any
successful operation; use a JSONata condition to evaluate application health.
Connection reachability alone does not prove application readiness.

### Configuring the setup forms

The built-in workflows live in
`backend/configuration/forms.yaml`.
Installation YAML can replace either workflow under `configuration_forms`:
`checks-select` or `checks-edit`. Each replacement is a complete workflow definition
using the shared `fields`, `sections`, `defaults`, `actions`, conditional controls
and JSONata `map` contract. Copy the built-in definition as a starting point, then
change labels, descriptions, sections, defaults or mappings. Notification setup
also uses configurable forms; see [notification forms](NOTIFICATIONS.md#configurable-service-forms).
Defining a form does not itself create an arbitrary settings page.

The editor appends operation input controls in the `probe` section, prefixed
`input_`. The entry context supplies `revision`, `profile` (original definition),
`target`, `operation`, `has_operation`, `input_keys`, `destinations`, `id` and `path`.
Notification selection uses `value_key: id` so values are stable IDs. Retain the
built-in review/save/activate bindings when customizing forms. Backend schema,
operation eligibility, full configuration validation and revision/digest checks
remain authoritative regardless of the form.

The selection workflow can call `options` (inputs: `kind: targets`, or
`kind: operations` plus `target`) and `form` (`target`, `operation`, `revision`).
Use `~connection` for the connection probe. Editor workflows can call `review` or
`test` (`id`, `create`, `path`, `revision`, `profile`), `save` (`draft`, `digest` from
review), and `activate` (the saved `revision`). Probe testing never bypasses
scheduler eligibility checks. These APIs require administrator access.

The static browser demo uses the same exported workflow definitions and built-in
input controls. Saves and activation affect browser storage only; scheduled/live
probes and outbound notifications are disabled and clearly labeled.

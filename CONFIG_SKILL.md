---
name: configure-declarack
description: Create, adapt, validate, or troubleshoot Declarack system configuration for targets, environments, custom views, dashboards, actions, checks, and credential references. Use for operator configuration rather than implementing framework or adapter code.
---

# Configure Declarack

Produce a configuration that matches the user's installed Declarack version and
actual targets, with clear prerequisites and a verified save/apply workflow.
This file is a portable agent instruction document: ask an assistant to read it
before setting up configuration. It does not require a particular AI product.
If a skill loader requires a directory entrypoint, copy this file into that
skill's `SKILL.md`; keep its frontmatter and instructions together.

## Configuration authority

The database holds saved and active configuration revisions. Files seed an empty
installation; later external edits require explicit import or startup
`DECLARACK_CONFIG_FORCE_LOAD=1`. GUI save and activation are separate. Optional
`DECLARACK_CONFIG_WRITE_BACK=1` publishes local files before activation; otherwise
GUI edits do not change import files. Both flags default to off. Use
[the current storage contract](https://github.com/daniellmorris/declarack/blob/main/docs/STORAGE.md#active-system-configuration)
for source imports, publication, recovery and backup requirements.

## Credentials

Use top-level `credentials` profiles for connection credentials and optional
first-administrator bootstrap, including file references. Login accounts live in
the database separately from YAML. Targets/tunnels select `credential`; registries
map hostnames to basic profile IDs; Git uses an allowed ID list. Do not emit removed target fields
`identity_file`, `known_hosts_file`, `user`, `bearer_token_file`, or target-local
credential objects. See [the schema](https://github.com/daniellmorris/declarack/blob/main/docs/CREDENTIALS.md).

## Locate the relevant references

When a checkout is available, use its maintained files and adapter definitions.
Otherwise use the linked repository references, matching the installed release
rather than assuming `main` matches an older installation. If the files cannot be
accessed, request the relevant configuration/schema instead of inventing fields.

| Task | Reference in this repository |
| --- | --- |
| Schema, operation bindings, views, auth and storage | [docs/CONFIGURATION.md](https://github.com/daniellmorris/declarack/blob/main/docs/CONFIGURATION.md) |
| Folder merge, GUI editing, review, history and reload | [docs/CONFIG_FOLDERS.md](https://github.com/daniellmorris/declarack/blob/main/docs/CONFIG_FOLDERS.md) |
| Ready-made fragments and prerequisites | [configurations/snippets](https://github.com/daniellmorris/declarack/tree/main/configurations/snippets) and its `catalog.json` |
| Multi-target page layouts and JSONata context | [docs/CUSTOM_PAGES.md](https://github.com/daniellmorris/declarack/blob/main/docs/CUSTOM_PAGES.md) |
| Environments, target grouping and scheduled checks | [docs/ENVIRONMENTS_AND_CHECKS.md](https://github.com/daniellmorris/declarack/blob/main/docs/ENVIRONMENTS_AND_CHECKS.md) |
| Generic forms, dynamic selectors and workflows | [docs/FRAMEWORK_WORKFLOWS.md](https://github.com/daniellmorris/declarack/blob/main/docs/FRAMEWORK_WORKFLOWS.md) |
| Git stack sources and registry credentials | [docs/REGISTRIES_AND_GIT_SOURCES.md](https://github.com/daniellmorris/declarack/blob/main/docs/REGISTRIES_AND_GIT_SOURCES.md) |
| Local users, session/CSRF clients and native/proxy TLS | [docs/USERS_AND_TLS.md](https://github.com/daniellmorris/declarack/blob/main/docs/USERS_AND_TLS.md) |
| Configured roles and operation grants | [docs/AUTHORIZATION.md](https://github.com/daniellmorris/declarack/blob/main/docs/AUTHORIZATION.md) |
| Database setup and storage migration | [docs/STORAGE.md](https://github.com/daniellmorris/declarack/blob/main/docs/STORAGE.md) |
| Runnable HTTP API tutorial | [examples/tutorial-api](https://github.com/daniellmorris/declarack/tree/main/examples/tutorial-api) |
| Built-in capabilities and executor contracts | [backend/adapters](https://github.com/daniellmorris/declarack/tree/main/backend/adapters) |

Read only the references needed for the requested configuration. The app also
provides **Settings → Example snippets** with search, categories, prerequisite
links and Copy YAML. The documentation site publishes the same catalog.

## Establish the inputs

Inspect an existing config before proposing a replacement. Determine the intended
connections, target IDs, enabled capabilities, environment/page placement and
storage source. For an HTTP integration, obtain representative JSON responses and
verified methods/paths for reads and actions. Identify container-visible socket,
source, credential and SSH known-hosts paths; a host path is not automatically
available inside Declarack.

Reuse supplied values and existing IDs. Ask for missing facts that affect
correctness; for illustrative output, mark assumptions and placeholders plainly.
Do not fetch credentials from unrelated accounts or treat example endpoints as
real deployment destinations. Stay within the user's requested setup scope.

## Choose the configuration layer

- **Deployment/bootstrap:** container mounts, Docker socket, environment variables,
  Docker secrets, selected config path and data-volume persistence.
- **System YAML:** `targets`, `operations`, `views`, `environments`, `pages`,
  `checks`, `notifications`, `notification_defaults`, `batches`, `integration_templates`, `configuration_forms`, `roles` and optional installation `auth`.
  Empty `targets: {}` is supported for first-time setup.
- **Application source:** a managed application's Compose YAML and its saved
  stack/project source. This is different from Declarack's own system config.
- **Runtime state:** saved application-source metadata, checks, operation history
  and configuration revisions. Persist the selected database for those views (SQLite by default, or PostgreSQL).

Prefer a configuration folder for editable installations. `DECLARACK_CONFIG`
selects one file or a recursively merged folder. Every fragment needs its root
section wrapper; filenames do not imply sections. Visible `.yaml`/`.yml` files
merge in case-sensitive relative-path order. Mappings merge recursively; lists,
scalars and different types replace earlier values. Lists do not append. Duplicate
keys within a YAML document are rejected. There is no include syntax, deletion
marker or automatic environment interpolation in system YAML.

Use numbered filenames and dependencies from the snippet catalog as a starting
point. When overriding an existing list, supply the complete desired list. Do not
concatenate examples that repeat root keys into one document; keep separate files
or explicitly merge their mappings. Do not point the application at the entire
example catalog: it contains alternative configurations and incomplete fragments.

## Assemble targets and presentation

1. Choose the supported connection: `docker_socket` for Docker/Swarm, `ssh` for
   host operations, or `http` for an upstream API. Explicit Docker targets use
   `swarm: true` or `false` to choose mode. Inspect built-in YAML for view IDs
   available on that provider. Docker standalone has no native Swarm configs/secrets.
2. Reuse built-in views before defining custom ones. A custom view names an
   inventory operation, JSONata rows/columns and optional details/forms/actions;
   a page binds that view to a target, and the target enables the page in
   `pages`. Use an unused ID when defining a separate custom view. Add new
   execution mechanisms in adapters.
3. An operation selects a registered executor in a provider binding, with declared
   inputs and execution definitions. View/action bindings pass inputs to named
   operations. Use the installed schema for allowed request fields and validation.
4. Environments group target IDs; they do not own the targets' view definitions.
   Explicit grouping can leave check-only targets outside environment navigation.
   Settings and auth remain top-level. Navigation visibility is not authorization.
5. A custom page defines an ordered `blocks` list (metric, table, chart, group,
   view or form), unique block
   IDs and shared `layout` settings. Groups nest blocks, default to one inner column,
   and accept inner `columns`/`gap` alongside outer `span`/`min_height`. Named sources
   refer to enabled read operations on specific targets. Page expressions receive `data.<source-name>` results;
   view expressions receive that view's result/rows. Inspect actual response
   envelopes before mapping. Action-only operations cannot become page read sources.
6. Place pages through `environments.<id>.pages`; set `environments.root.pages`
   explicitly to control home placement. `top_level` is no longer supported. On-demand/manual sources remain explicit
   collection actions; opening a dashboard should not silently launch node metrics.

### Dashboard layout and groups

Use one ordered `blocks` list. Do not emit the removed custom-page `cards`,
`panels`, `charts` or `wide` fields. Metrics use `type: metric`, `title` and `value`;
charts use `type: chart` plus `chart: line|area|bar|stacked_bar|donut|gauge|progress|sparkline`.
View-level environment summary cards and resource panels are separate schemas.

Page layout defaults to 12 desktop columns and normal spacing. Blocks default to
full parent width. `layout.span` selects columns and `layout.min_height` sets a
minimum, not a clipping height. Blocks in one desktop row stretch together.

When someone wants two small metrics stacked beside one taller chart, use a
`type: group` with child `blocks`, rather than invented row spans or coordinates.
Its title is optional. Outer `layout.span` refers to parent columns; group
`layout.columns` controls the inner grid (default 1), and `layout.gap` controls
child spacing (default normal, not inherited). Children default to full inner
width. For example, a group spanning 3 of 12 page columns can stack two metrics
beside a chart spanning 9 columns with `min_height: 360`. Inner rows share the
available height and grow with content. Below 1024px all grids stack in order.

Block IDs must be unique across the whole page. The total limit is 64 blocks,
including groups; nesting is limited to four block levels including top-level
blocks. A group's source list defaults to its enclosing scope; children inherit
it or select a subset. Groups add no query, new JSONata context, authorization
grant or storage. Specify leaf dependencies to avoid waiting on unrelated sources.

Use `46-grouped-dashboard` from the shared snippet catalog with its
`10-local-docker` prerequisite as a runnable starting point. Preserve other page
IDs when replacing `environments.root.pages`. Read the
[group guide](https://github.com/daniellmorris/declarack/blob/main/docs/CUSTOM_PAGES.md#groups-smaller-blocks-beside-a-taller-block)
for the exact schema and responsive behavior. Validate the fully merged config;
verify desktop grouping and phone stacking when changing layouts.

### Expanding dashboard table rows

For a parent table whose child data is already present in a page source, use
`children` with a required stable parent `row_id`. Missing/duplicate parent IDs
disable expansion. Child `rows` sees page `data`/`sources` plus `parent`; for
example `($id := parent.id; data.inventory.items[owner_id=$id])`. Child columns see
each selected child row. Use `identity` and `expand_label` for clear expander labels.
Include all child data sources in the parent table's `sources` dependencies.

Cached children need `title`, `rows`, `columns`; optional fields are `row_tone`,
`row_id`, `limit` (1–100, default 10), `identity`, `expand_label`. They share related-table search, sorting, paging, formats and tones. They perform no new query.
Do not emit `operation`, `inputs`, actions, resource links or nested `children` in
this contract. API-backed view related resources remain a different workflow.
See the [expansion guide](https://github.com/daniellmorris/declarack/blob/main/docs/CUSTOM_PAGES.md#expandable-dashboard-table-rows).

### Numeric formats and tones

Keep metric and column values numeric; use `format` for display instead of
stringifying/rounding JSONata values. Formats are `number`, `compact`, `bytes`
(raw bytes, binary units), `duration` (seconds), `latency` (milliseconds), and
`percent` (0–100 input, not a fraction). The object form accepts only `type` and
`precision` (integer 0–6). Sorting and exports retain the raw mapped numeric value;
full values remain in tooltips and accessible labels. Convert units explicitly in
JSONata where necessary, and preserve unknown values rather than substituting zero.

Metric `tone` and table `row_tone` accept static `success`, `warning`, `destructive`,
`info`, `muted`, `default`, or JSONata returning one of these (`active` also means
success). Row tones are evaluated per mapped row, metric tones against page context.
Cell tones and badge mappings share the palette. Keep healthy rows neutral unless
color adds meaning; use warning/critical row tints with explicit status text. Never
classify an empty observation window as healthy solely because its latency is zero.
See the [format and color contract](https://github.com/daniellmorris/declarack/blob/main/docs/CUSTOM_PAGES.md#value-formats-and-semantic-colors)
for exact units and examples. These are generic presentation options: domain
thresholds and labels belong in configuration, not React or core policy code.

### Minimal HTTP integration example

This is a complete system-config example assuming `GET /items` returns
`{"items":[{"id":"one","name":"Example","status":"running"}]}`. Replace the
reserved `.invalid` address with the real API. No connection is tested by this
example, and it adds no writes or scheduled work.

```yaml
targets:
  example_api:
    label: Example API
    connection: http
    base_url: https://api.example.invalid
    pages:
    - example.items
operations:
  example.items.list:
    bindings:
      http:
        executor: http.request
        path: /items
views:
  example.items:
    title: Items
    group: Applications
    operation: example.items.list
    rows: items
    columns:
    - label: Name
      value: name
    - label: Status
      value: status
      badges:
        running: active
        stopped: muted
environments:
  example:
    label: Example environment
    targets:
    - example_api
pages:
  example-summary:
    title: Example summary
    sources:
      inventory:
        target: example_api
        operation: example.items.list
    blocks:
    - id: metric-1
      type: metric
      value: $count(data.inventory.items)
      title: Items
      layout:
        span: 3
```

Read the linked workflow and page guides before extending this with forms,
mutations, related resources, bulk actions or dynamic lookup operations. Add
confirmed actions with appropriate labels/icons only for verified API behavior.

## Credentials, scheduling and Swarm scope

Prefer credential references to mounted files or Docker secrets. Installation
auth uses `auth: {provider: local, bootstrap_credential: PROFILE, session_hours: 8}`;
the basic profile reference is optional and seeds only the first administrator
when users are empty. Otherwise use `DECLARACK_ADMIN_USERNAME` (default `admin`)
and either `DECLARACK_PASSWORD_FILE` or `DECLARACK_PASSWORD`. Existing users ignore
bootstrap secret changes; use Administrators or host recovery to reset passwords.
Do not emit removed `auth.provider: basic` or `auth.credential`; clients must use
login cookies and CSRF/action headers. The protected `administrator` role has full installation access. Configure other
roles with explicit operation IDs and target IDs, activate configuration, then
assign those role IDs through Settings → Users. Assignments live in the account
database; role changes revoke sessions. Adapter role templates in Settings → Roles can
create reviewed roles with explicitly chosen targets; templates never assign users
or automatically update existing roles. Installation APIs outside the documented
user permissions and background/bulk execution remain Administrator-only. Inline bootstrap values remain in configuration history and exports.
Native TLS is configured through deployment environment variables, not YAML;
persist generated `/data/tls` files even with PostgreSQL and configure explicit
proxy trust for HTTPS termination. There is no ACME or automatic renewal.
Supported Docker targets have separate `registry_credentials` and
`git_credentials` mappings. Git access and image-registry access are distinct.
Registry profiles match image hostnames; Git profiles match host and transport.
Select a configured Git profile in either the Swarm stack or Compose project
editor. Read the source guide for each mode's checkout, bind-mount, and branch
tracking behavior.

For SSH, mount the identity and known-hosts files. Swarm uses a manager socket or
manager tunnel and short-lived jobs for worker-local work; it never SSHs into
workers. Downloaded repository files do not provision bind-mount paths on workers.

Add checks only when scheduled behavior is requested. A check refers to a target
and optionally an eligible read/check-safe operation, with `healthy` JSONata,
interval and failure/recovery thresholds. A connector check omits the operation.
Loading/reloading checks starts their schedules; results need persistent storage.
Checks do not perform automatic GitOps deployment. Configure named `notifications` destinations and each check's `notify` list for outbound failure/recovery alerts. `notification_defaults` sets title/body placeholders and an optional Declarack `base_url`; a check's `notification_template` overrides title/body without resetting health state. Review/save and activate these changes separately; see [notification setup](docs/NOTIFICATIONS.md).
Batches expose explicit multi-target operations; use the batch schema for inputs,
results and confirmations rather than inventing a per-target loop in JSX.

## Anonymous dashboards and public checks

Anonymous access is opt-in and configured under `auth.anonymous`. It is not a
login account. Signed-out visitors see only the selected public workspace; signed-in
users keep their own roles without inheriting anonymous grants. Cloudflare Access
or other proxy authentication is independent and remains in effect.

```yaml
auth:
  anonymous:
    pages: [public_dashboard]
    roles: [public_reader]
    checks: [service_health]
roles:
  public_reader:
    grants:
      - targets: [public_api]
        operations: [status.read]
```

The IDs above must exist in the merged installation config. Global custom dashboards
can use metric, chart, table and group blocks; forms and resource-view blocks are
rejected. Roles may grant only selected dashboards' foreground read sources.
Sources must be inventory reads or explicitly `read_only: true`; requests are
restricted to the declared inputs and their schema defaults. Resource links are
removed from public presentation. Administrator, installation and mutation grants
are rejected for anonymous roles.

A displayed metric does not redact its source response: anonymous clients can read
its complete returned data. Review the full response and source inputs before
publication; prefer a dedicated read operation with JSONata `map` for a sanitized
summary. Custom read declarations are an administrator contract, not a sandbox.

`checks` explicitly selects public check IDs. A checks-only installation can omit
`pages` and `roles`. Visitors can read status and up to 100 recent results, with
raw probe errors, target/operation/input/condition definitions and notification
settings excluded. Publishing a check does not grant its underlying operation.
Run, pause, resume and configuration writes stay protected. New checks are private
until added explicitly. Anonymous reads are rate-limited per peer and controller.

Use Settings → Configuration to review, save and activate separately; anonymous
access changes do not require a restart. Settings → Roles displays saved public
access settings. Remove `auth.anonymous` and activate to disable public access.
See [anonymous authorization](docs/AUTHORIZATION.md#anonymous-dashboards) and the
[complete example](configurations/anonymous-dashboard.yaml). Validate the full
merged configuration and test both anonymous reads and denied writes.

## Validate and apply

Validate the complete merged config, not just each fragment's YAML syntax. In a
checkout with dependencies installed, a non-applying validation can use:

```sh
.venv/bin/python - /path/to/config-or-folder <<'PY'
import sys
from pathlib import Path
from backend.server import load_dashboard
config = load_dashboard(Path(sys.argv[1]))
print(f"Valid configuration: {len(config.targets)} targets")
PY
```

Use an environment with the required mounted files for configurations that refer
to credentials or SSH identities. Report missing paths rather than bypassing
validation. Schema validation does not prove connection reachability or JSONata
mapping correctness against real responses; verify those separately with read
operations and sample data. For catalog edits, run
`python -m unittest backend.tests.test_configuration_snippets` in the project
Python environment. Do not start a full application test suite for ordinary
operator YAML edits unless its scope makes that useful.

In an editable folder installation, a writable config mount and
`DECLARACK_CONFIG_EDIT=1` enable GUI edits and new files. Use **Review & save file**
or **Review new file** to validate and inspect source/effective merged diffs,
then **Save file**. **Reload configuration** separately applies the saved source.
**Test all connections** checks reachability without saving or applying. Auth and
legacy-workspace changes can require restart. Local history restores one file to
a draft, not an atomic whole-folder rollback. Single-file, Git-backed and
Swarm-config-backed stores have different edit/publication limits; use the
installed provider's documented flow.

Return the exact filenames/YAML or minimal patch, required mounts/credential
references, validated assumptions and steps to apply. State what was actually
validated, which connections were tested, and whether changes were only drafted,
saved or applied. Preserve existing unrelated definitions and runtime workloads.

HTTP targets optionally accept `max_response_mib` (integer 1–64, default 2).
Set it on the target when a legitimate inventory exceeds the default response limit;
for example, `max_response_mib: 16`. This bounds bytes read before JSON parsing.

Set `exports: false` on a dashboard table block or resource view to hide both
CSV and JSON export buttons for that table. Omit it or set `exports: true` to
show them (the default). This is a presentation setting, not an access-control
restriction; users can still access data they are permitted to view.

## Pages and reusable views

The UI contract is `views` plus `pages`; do not produce the removed `features`
key. Targets enable `pages`, not `views`. Reusable views keep inventory, selectors,
details, workflow forms and action bindings. Adapters register view files and
optional page-template files. A view supplies an implicit same-ID one-view page
unless a page template overrides it. Bind template view blocks with `$target`;
global pages bind concrete target IDs.

Pages support `type: view` blocks (`view`, `target`, optional static `inputs`,
`refresh`, title and placement) and `type: form` blocks (`target`, `workflow`,
`refresh` and placement). After successful writes, refresh destinations can name
page sources or view block IDs; those namespaces must not overlap. View actions
also reload their own inventory. Sources are optional for view/form-only pages.
Operation `read_only: true` enables a view-independent page read; optional JSONata
`map` normalizes raw results before presentation. Do not put writes in read sources.
See [the complete page/view guide](https://github.com/daniellmorris/declarack/blob/main/docs/PAGES_AND_VIEWS.md)
for route, authorization, migration and data ownership rules.

## Authenticated MCP setup

An empty installation supports `targets: {}`. Settings → AI assistant access provides expiring,
revocable administrator tokens and connection instructions for Streamable HTTP
clients with bearer-header support. The endpoint is `/mcp`; anonymous dashboard
grants do not apply. This version has no OAuth sign-in. Read tokens expose saved
YAML, including any inline secrets; never put the MCP token in configuration.

Use `configuration_guidance` and `configuration_read`, read the relevant guide
and shared example resources, then draft files. `configuration_review` validates
the complete merge and supplies source/effective diffs and a digest. Show those
changes to the user before `configuration_save` with the same draft/revision/digest.
Ask for save confirmation unless the user explicitly opts out for the requested
change. Activate only when requested, with a separate confirmation unless the user
opts out for activation too. Use the latest saved revision for
`configuration_activate`. A token requires
`configure` for review/save and `activate` for activation. Separately granted
workload scopes support inspection, reviewed deployments, service actions, and
enabled named operations on selected targets. A token can combine both kinds of
access. Declarack enforces the grants and reviewed inputs. Chat approval for
workload actions follows the user's preference. See [MCP setup](docs/MCP.md)
for limits and revocation.

The [Codex/Claude plugin](docs/AI_PLUGINS.md) packages connection, configuration,
and workload skills plus a client-managed stdio connector to this endpoint.
Connection credentials stay in a private local file outside the plugin.
Settings → AI assistant access includes installation instructions.

### Guided check configuration forms

Checks offers Create/Edit using installation-configurable workflows. See
[guided check setup](docs/ENVIRONMENTS_AND_CHECKS.md#guided-check-setup).
`configuration_forms.checks-select` and `configuration_forms.checks-edit` replace
the complete built-in workflow definitions in `backend/configuration/forms.yaml`.
Operation schemas supply typed probe inputs. Preserve review/digest/save and
separate activation bindings; backend safety rules always apply. Draft probe
tests do not persist results or send alerts. Use YAML to change an existing
check's target/operation or consolidate definitions from multiple documents.

Notification setup also uses `configuration_forms`: adapters supply service forms
with `purpose: notification`, typed `fields` and a JSONata `profile` expression.
The shared `notifications-select`/`notifications-edit` workflows handle creation
and reviewed save/activation. Existing destinations remain URL/file-reference
profiles; no service-specific fields are persisted separately. See
[service form authoring](docs/NOTIFICATIONS.md#configurable-service-forms).

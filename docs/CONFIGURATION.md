# Declarack configuration guide

New to the model? Read [How configuration fits together](site/start/configuration-model.md)
for diagrams and the configuration workflow. The [pages and reusable views guide](PAGES_AND_VIEWS.md)
explains the current UI model and its [breaking migration](PAGES_AND_VIEWS.md#breaking-configuration-change).

Declarack's main YAML is the **system configuration**. It describes the environments
Declarack connects to, the capabilities it exposes, the operations it can execute,
how their results appear, and the installation's authentication. A dashboard layout
is one part of that configuration.

The existing filename `dashboard.yaml`, environment variable `DECLARACK_CONFIG`,
Python class `Dashboard`, and Settings terminology remain supported. This guide
uses “system configuration” to describe their scope; it does not rename those interfaces.

## Contents

- [The configuration layers](#the-configuration-layers)
- [Loading and validating configuration](#loading-and-validating-configuration)
- [Targets and connections](#targets-and-connections)
- [Operations, bindings, and inputs](#operations-bindings-and-inputs)
- [Views and the UI renderer](#views-and-the-ui-renderer)
- [Environment summaries](#environment-summaries)
- [Pages, templates, and composition](#pages-templates-and-composition)
- [Actions and workflows](#actions-and-workflows)
- [Related resources and child rows](#related-resources-and-child-rows)
- [A complete HTTP integration](#a-complete-http-integration)
- [Settings editing and storage](#settings-editing-and-storage)
- [Authentication and credential files](#authentication-and-credential-files)
- [Runtime environment variables](#runtime-environment-variables)
- [Application sources and persistent state](#application-sources-and-persistent-state)
- [Adapter packages and extension boundaries](#adapter-packages-and-extension-boundaries)
- [Troubleshooting and current limits](#troubleshooting-and-current-limits)

## The configuration layers

The main relationships are references between named definitions, rather than a
hierarchy of inherited settings. Open any diagram for a full-size view.

[![System configuration relationships: environments expose pages and group targets; pages bind views, forms and sources to targets; operations execute through adapters. Credentials, roles, checks and batches reference those definitions.](site/assets/diagrams/configuration-references.svg)](site/assets/diagrams/configuration-references.svg)

**Read this from the page outward:** targets enable page templates, while a page
binds each view instance, form or read source to a target. Reusable views describe
UI; operations describe calls and reusable data normalization. Credentials provide
connection authentication, and roles grant operation permissions. Environments
organize navigation without owning those definitions or granting access.

| Layer | Examples | Where it lives |
| --- | --- | --- |
| Deployment/bootstrap | Port mapping, socket/host mounts, config source, process environment, Docker secrets | Docker Compose, Swarm service spec, environment variables |
| System configuration | Targets, environments, pages, reusable views, operations, credentials, roles and checks | Active database revision; `DECLARACK_CONFIG` supplies import/export source documents |
| Adapter definitions | Connection/executor code, built-in operations and UI definitions | `backend/adapters/*`, optional mounted adapter packages |
| Application source | An application's Compose YAML, GitHub repository/ref, stack deployment inputs | Saved source records, mounted folders, GitHub |
| Runtime state | Administrators, sessions, login limits, saved stack metadata/PATs, Compose sources, browser table preferences, terminal sessions | Database, data directory, browser storage, process memory |

The system config does **not** replace an application's Compose file or the Docker
daemon's `daemon.json`. It does not continuously reconcile container state. Its
operations run when requested; enabling a view is not a command to deploy an
application. An HTTP environment is just as valid as a Docker environment.

Start with the [included configuration catalog](../configurations/README.md) for
Docker, Swarm, SSH, Prometheus, or Grafana. See [health checks](HEALTH_CHECKS.md)
for current health integrations and persisted checks, and [notifications](NOTIFICATIONS.md)
for Apprise destinations, routing and delivery limits.
Upgraders should read the [Declarack rename guide](RENAMING.md).

The main file has these recognized top-level sections:

```yaml
targets: {}                # Named connections; empty enables first-time setup
operations: {}             # Reusable reads/writes, inputs and optional result mapping
views: {}                  # Reusable inventory, details, forms and action bindings
pages: {}                  # Layouts, sources, view instances and standalone forms
environments: {}           # Target groups and page/navigation placement
credentials: {}            # Named inline/file-backed credential profiles
roles: {}                  # Operation grants, optionally scoped to targets
checks: {}                 # Scheduled connection/read evaluations
notifications: {}          # Named Apprise destinations; see NOTIFICATIONS.md
notification_defaults: {}  # Shared message title/body templates and optional base_url
batches: {}                # Multi-target operation workflows
integration_templates: {}  # Trusted connection setup presets
configuration_forms: {}    # Shared check and notification setup workflows
# auth: ...               # Local account bootstrap, sessions and optional anonymous dashboards
```

Adapters supply built-in operations, reusable views and optional page templates.
Custom operation/view IDs must be unique; a custom definition cannot replace an
installed operation/view with the same ID. Page definitions can override a
same-ID page template. A reusable view supplies an implicit same-ID standard page
unless an explicit page template overrides it.

These sections have separate responsibilities:

| Section | Relationship |
| --- | --- |
| `targets` | Supplies connections and enables page templates with `pages: [...]` |
| `operations` | Defines what can be called on a compatible target |
| `views` | Defines reusable management UI without fixing a target |
| `pages` | Binds view instances and forms to targets and arranges all UI blocks |
| `environments` | Groups targets and exposes pages; it does not grant permissions |
| `roles` | Grants operation permissions; user accounts hold role assignments |

A page can have zero, one or several reusable views. It can query a single target
or several targets. Forms and views can run configured actions and refresh named
page sources or view instances after success. Pages made only from views/forms
may omit `sources`; data blocks still need read-source dependencies.

The removed `features` section and target `features`/`views` enablement lists are
not accepted. Targets enable **pages**, while top-level `views` holds reusable UI
definitions. The [composition reference](PAGES_AND_VIEWS.md) includes complete
examples and the new detail/workflow routes.

## Database authority and file synchronization

The active system configuration lives in the database. YAML files seed an empty
installation and remain explicit import/export sources. GUI saves create a saved
database revision; **Activate configuration** updates the active revision. On
restart, the active revision is loaded, not pending saved changes or edited files.
`DECLARACK_CONFIG_FORCE_LOAD=1` imports the configured source on every startup;
`DECLARACK_CONFIG_WRITE_BACK=1` writes local files before GUI activation. Both
default to off. GUI editing defaults to enabled; disable it with
`DECLARACK_CONFIG_EDIT=0`. See [configuration authority and recovery](STORAGE.md#active-system-configuration)
for exact flag combinations, publication providers and write-back recovery.

[![Edit a draft, validate and review it, save an immutable database revision, then explicitly activate it. Saving alone does not change the running configuration.](site/assets/diagrams/configuration-editing.svg)](site/assets/diagrams/configuration-editing.svg)

The diagram follows GUI editing. Importing changed source files is an explicit
workflow; it does not make files a second active configuration store. Restoring
history loads a draft that must be reviewed and saved before activation.

## Loading and validating configuration

On the first startup without `DECLARACK_CONFIG`, Declarack probes the Docker
socket and seeds a Swarm or standalone target if reachable. If probing fails, it
starts with `targets: {}` and offers AI/MCP setup. Settings is available for that
empty installation too. Later restarts load the active database revision.

With a file, Declarack loads exactly the targets in that file; it does not add the
automatic local target. Mount the configuration and all referenced paths into the
container, then set the environment variable. For the repository's `compose.yaml`,
a small override can be:

```yaml
# compose.config.yaml; paths assume this file is in the repository root.
services:
  declarack:
    environment:
      DECLARACK_CONFIG: /etc/declarack/dashboard.yaml
    volumes:
      - ./docs/examples/http-environments.yaml:/etc/declarack/dashboard.yaml:ro
```

```sh
# Set DECLARACK_PASSWORD in your shell or deployment environment first.
docker compose -f compose.yaml -f compose.config.yaml up -d --build
```

The base Compose deployment supplies its existing socket and data mounts. Change
the example API addresses before using those environments. Settings load at startup. Local files and folders can also be explicitly reloaded
from top-level Settings after external edits. Reload validates before swapping the
running model; invalid changes retain the previous model. Authentication changes still need restart. There is no automatic file/Git watcher.
See the [folder merge/reload guide](CONFIG_FOLDERS.md) for exact rules and limits.

For a local schema check from the repository, with backend dependencies installed:

```sh
python - <<'PY'
from backend.server import load_dashboard
config = load_dashboard("docs/examples/http-environments.yaml")
for target in config.public()["targets"]:
    print(target["id"], target["provider"])
PY
```

This loads trusted adapter Python and validates references and executor definitions.
It does not execute inventory operations or prove upstream connectivity. Credential
files referenced by the configuration must exist even for validation. JSONata
expressions are evaluated in the frontend; startup validation checks required field
shapes, not every expression's syntax or every UI option.

General rules:

- YAML files are limited to 1 MiB. Swarm config saves have a stricter 500 KiB limit.
- Duplicate YAML keys fail validation. Merge into existing top-level mappings.
- IDs for targets, views, operations, and adapters start with a lowercase letter,
  followed by lowercase letters, digits, `_`, `.`, or `-`; maximum length is 80.
- Labels and titles are human-readable and may contain spaces/capitalization.
- Paths refer to the filesystem **inside Declarack**, unless a particular setting
  explicitly identifies a remote or worker-host path.
- The YAML loader does not perform environment substitution, includes, or shell
  expansion. `${TOKEN}` in this YAML is a literal string. Docker Compose's own
  `${...}` substitution applies to deployment Compose files, a separate layer.

## Configuration folders

A folder is one large recursive configuration merge, not a collection of separate
apps. Files load in relative filename order, mappings merge, and later scalars/lists
replace earlier values. Use [CONFIG_FOLDERS.md](CONFIG_FOLDERS.md) for source browsing,
manual reload, a working example, and the current local-storage-only boundary.

## Root environment and navigation

Use **Settings → Home & environments** for a form editor backed by the same YAML
review/save/reload workflow. See [the environment editing guide](CUSTOM_PAGES.md#editing-home-and-environments-in-the-gui).

`environments.root` is the reserved Home environment and always exists. Configure
its `label`, `pages`, `batches`, `targets` and ordered `navigation` just like other
environment placement. Root defaults to no targets or batches and all custom pages.
An explicit root `pages` list replaces the default. Built-in installation tools
can be ordered, grouped, renamed or hidden through root navigation; Settings
remains installation-wide. See [page and fleet placement](CUSTOM_PAGES.md#global-and-environment-placement)
for the complete schema and example. The former page `top_level` flag is removed.

## Targets and connections

A target is a named connection, not an environment. Its `connection` selects an adapter; that adapter
reports a provider used to choose operation bindings.

| Connection/settings | Selected provider | Purpose |
| --- | --- | --- |
| `docker_socket`, no `swarm` or `swarm: false` | `docker_standalone` | Standalone Docker engine |
| `docker_socket`, `swarm: true` | `docker_swarm` | Swarm manager |
| `ssh` | `ssh` | Commands/collectors on an SSH host |
| `http` | `http` | An upstream API |

Common target keys are `label`, `connection`, and `pages`. `pages` is an
ordered list of page-template IDs, not inline page or view definitions. Templates
bind `$target` to this target's ID. Navigation preserves their order within page
groups. Referenced views and operations must support the target's provider;
enabling Swarm configs/secrets pages on standalone Docker fails validation.

Optional target `operations` explicitly enables declared operation IDs without a
management view, for example for a check-only connection. Page/view references
also derive operation availability. A globally placed page can instantiate a view
on a target with `pages: []`; that target has no standalone navigation pages.

### Built-in page availability

These standard page IDs instantiate same-name reusable views.

| Page IDs | Compatible providers / scope |
| --- | --- |
| `overview`, `services`, `nodes`, `tasks`, `stacks`, `configs`, `secrets` | Swarm manager |
| `compose`, `images`, `disk_usage` | Standalone Docker |
| `containers` | Standalone engine or selected/all Swarm node inventories; manager-engine lifecycle actions, worker inspection and task terminals |
| `networks` | Standalone engine or selected/all Swarm node network instances; mutations use the manager |
| `volumes` | Standalone engine or node-local Swarm jobs; automatic inventory on page open; explicit size collection |
| `host_metrics` | Swarm node jobs or SSH host; manual collection |

Resource-specific behavior and current action coverage are documented in
[DOCKER_ACTIONS.md](DOCKER_ACTIONS.md). This list does not imply every Docker CLI
flag is exposed by every view.

### Local Docker and Swarm

```yaml
targets:
  lab:
    label: Local Docker
    connection: docker_socket
    socket: /var/run/docker.sock
    pages: [compose, containers, images, networks, volumes, disk_usage]
  production:
    label: Production Swarm
    connection: docker_socket
    socket: /run/production-docker.sock
    swarm: true
    agent_image: registry.example.com/declarack@sha256:REPLACE_WITH_IMAGE_DIGEST
    host_metrics: true
    worker_socket: /var/run/docker.sock
    metrics_disk_path: /var/lib/docker
    pages: [overview, services, nodes, tasks, stacks, configs, secrets, networks, volumes, host_metrics]
```

These socket paths must already be mounted or otherwise supplied. Defining two
targets pointing at one socket does not create two independent environments.

| Docker target key | Meaning |
| --- | --- |
| `socket` | Absolute Unix socket path inside Declarack; mutually exclusive with `ssh_tunnel` |
| `swarm` | Boolean, default false; Swarm operations require an active manager |
| `agent_image` | Same Declarack image available to worker nodes, preferably pinned by digest |
| `host_metrics` | Enable Swarm host-metric jobs; enabling the view alone is insufficient |
| `worker_socket` | Docker socket **on each worker host**, default from runtime settings |
| `metrics_disk_path` | Absolute **worker-host** path whose filesystem capacity is measured |
| `stack_root` | Mounted source-folder root; falls back to `DECLARACK_STACK_ROOT`, then `/stacks` |
| `host_root` | Optional host filesystem mapping for viewing reported Compose source files |

Swarm node-local work uses short-lived jobs pinned to nodes. The manager reads the
results and removes jobs. It never SSHes into individual workers. Remote terminals
also use temporary Swarm relay jobs, not worker SSH. See [action coverage](DOCKER_ACTIONS.md).

### Remote Docker or Swarm through a manager tunnel

```yaml
targets:
  remote_swarm:
    label: Remote production
    connection: docker_socket
    swarm: true
    ssh_tunnel:
      host: manager.example.com
      port: 22
      remote_socket: /var/run/docker.sock
      credential: tunnel_remote_swarm
    agent_image: registry.example.com/declarack:YOUR_VERSION
    pages:
    - overview
    - services
    - nodes
    - tasks
    - stacks
    - configs
    - secrets
    - networks
    - volumes
credentials:
  tunnel_remote_swarm:
    type: ssh
    username: declarack
    private_key:
      file: /run/secrets/manager_ssh_key
    known_hosts:
      file: /etc/declarack/known_hosts
```

The tunnel forwards the manager's Unix socket to a temporary local socket.
Declarack supervises/reconnects the SSH process. The SSH user needs access to the
remote Docker socket. Identity and known-hosts files must exist in Declarack;
host-key verification is enabled. `port` defaults to 22 and `remote_socket` to
`/var/run/docker.sock`. Use `swarm: false` and standalone views for a remote
standalone engine. This is distinct from `connection: ssh` below.

### SSH host

```yaml
targets:
  backup:
    label: Backup host
    connection: ssh
    host: backup.example.com
    port: 22
    pages:
    - host_metrics
    credential: ssh_backup
credentials:
  ssh_backup:
    type: ssh
    username: declarack
    private_key:
      file: /run/secrets/backup_ssh_key
    known_hosts:
      file: /etc/declarack/known_hosts
```

The SSH adapter executes configured commands on that host. The built-in metrics
collector requires remote `python3`; it is manual and does not supply an automatic
environment summary. A custom inexpensive SSH operation can supply a summary.

### HTTP API

```yaml
targets:
  inventory:
    label: Inventory API
    connection: http
    base_url: https://inventory.example.com/api
    pages:
    - asset_inventory
    credential: token_inventory
credentials:
  token_inventory:
    type: token
    token:
      file: /run/secrets/inventory_token
```

`max_response_mib` sets the HTTP response limit per target (integer 1–64, default 2).
For larger inventory responses, set `max_response_mib: 16` on that HTTP target.
The adapter reads at most the limit plus one byte and rejects oversized responses
before parsing. Higher limits allow larger memory use, including parsed JSON.

`base_url` may have a path prefix. A binding path `/assets` is appended to it, giving
`https://inventory.example.com/api/assets`. Userinfo, query strings, fragments, and
whitespace are not accepted in `base_url`. Bearer credentials require HTTPS.
An optional `ssh_tunnel` block uses the same SSH host/user/identity/known-hosts
settings as manager tunnels, with `remote_host` and `remote_port` for the TCP
upstream. They default to the URL host and HTTP/HTTPS port. The URL remains the
HTTP Host/TLS identity; SSH forwards through a private local Unix socket. Direct
HTTP behavior is unchanged when the block is absent. HTTPS certificate checks and
the HTTPS requirement for bearer credentials remain in effect. Settings connection
tests isolate temporary forwards; removed target forwards are retired on apply.
See the [running multi-environment lab](../examples/multi-environment/README.md)
for direct/tunneled Grafana and Prometheus configurations.

The adapter does not follow redirects. Requests default to JSON responses, have a
15-second upstream timeout, and a 2 MiB response limit. Arbitrary custom headers,
OAuth login flows, and configurable TLS client certificates are not implemented.

## Operations, bindings, and inputs

An operation is a named backend capability. Page sources, view actions,
standalone forms, batches or checks invoke its ID on an explicit target. The
target's provider selects a binding; its executor performs the work.

```yaml
operations:
  assets.inspect:
    bindings:
      http:
        executor: http.request
        method: GET
        path: /assets/{id}
        query:
          include: details
        inputs:
          id: {type: string}
```

`bindings` must be nonempty. A target exposes only the operations referenced by its
enabled pages, actions, selectors, detail views, workflows, or related resources.
Explicit target `operations` and page-source operations declared `read_only: true`
can also enable calls without a reusable view. A registered operation is not
automatically callable on every target. This is an installation capability
boundary; per-user role authorization is enforced separately on each call.

Optional operation `map` is bounded JSONata over the raw executor result, applied
before returning it to any caller. Use it for reusable data normalization. View
and page expressions then handle presentation. `read_only: true` is a trusted
configuration declaration permitting use as a page read source; it is not inferred
from the HTTP method. Put writes in actions, not automatic sources.

### How a configured call executes

[![An explicit operation and target pass backend permission and input checks, select an adapter binding, reach the upstream system with credential references, and return results to the page.](site/assets/diagrams/operation-execution.svg)](site/assets/diagrams/operation-execution.svg)

The page/view/form chooses the operation, target and input values; the backend
resolves and authorizes the call. An operation's optional `map` normalizes the
response before the UI applies its display expressions. A successful write can
refresh configured page sources and view instances; a data read does not imply a
write or continuous reconciliation. Checks and batches use the same operation
mechanisms without needing a visible resource page.

### Dispatch API

See the [HTTP API reference](API.md) for authentication, all endpoints, the
OpenAPI download and a runnable first-call tutorial.

The UI calls `POST /api/v1/targets/TARGET/operations/OPERATION/run` with the input
mapping as its JSON body. The response wraps executor output as `{"result": ...}`;
JSONata view expressions receive the inner result. State-changing HTTP requests
to Declarack require `X-Declarack-Action: 1`, the session cookie and
`X-Declarack-CSRF` from the auth snapshot, even when
the configured upstream operation is a read. Cross-site action requests are rejected.
`GET /api/v1/targets` exposes view metadata to authenticated users, not connection credentials.
These endpoints dispatch registered capabilities; they do not accept ad-hoc URLs,
commands, or view definitions from callers.

### Request executors

`http.request` and `docker.request` share `path`, `method`, `query`, `body`, and
`inputs`. HTTP calls use the target's configured API; Docker calls use the selected
engine. Methods are `GET` (default), `POST`, `PUT`, `PATCH`, and `DELETE`.

- `path` starts with `/`; no origin override, dot segments, query, or fragment.
- `{name}` placeholders refer to declared required inputs. Path values are encoded
  as individual path segments; query values are URL-encoded separately.
- `body` recursively substitutes string templates. An exact `'{count}'` preserves
  the input's JSON type; `'prefix-{count}'` produces a string.
- Literal braces in templates need Python-format escaping (`{{` and `}}`). Prefer
  a YAML mapping for a JSON body rather than embedding a JSON document in a string.
- Optional inputs cannot appear in these templates: absent inputs have no implicit
  default. Define separate operations when request shapes differ.
- `http.request` supports `output: json` (default), `json_lines`, or `text` through
  the shared decoder. Text becomes `{text: ...}`; JSON lines become `{items: [...]}`.
- `docker.request` can use `fields` to project top-level fields and
  `output: docker_logs` to decode Docker's log framing. Its specialized `projection`
  modes are used by built-in service/node views; prefer full responses for custom views.

### Input types

All fields are required unless `required: false`. Unknown supplied fields fail.

| Type | Validation |
| --- | --- |
| `string` | Up to 512 characters, no NUL |
| `text` | Up to 700 KiB encoded text, no NUL |
| `integer` | Actual integer; `min`/`max` default to 0/1000 |
| `boolean` | Actual boolean, not the strings `"true"`/`"false"` |
| `choice` | String in the declared nonempty `choices` list |
| `list` | Array with at most 20 items; executor supplies any item-level checks |

`label` supplies a human-readable action-form label. Backend schemas and executor
validation remain authoritative regardless of UI confirmation or field visibility.

### Command and specialized executors

| Executor | Binding-specific settings |
| --- | --- |
| `ssh.exec` | Fixed `command` argument list, `output`; optional built-in `script: host_metrics` |
| `swarm.exec` | `command`, `output`, `mount_profile`, `all_nodes`, `write`, `inputs.node_id` |
| `swarm.update` | Built-in version-aware service/node updates via `action` |
| `swarm.workflow` | Registered coordinating workflow selected by `handler` |
| `docker.volumes` | Built-in volume operations selected by `operation` |
| `docker.compose` | Built-in Compose actions selected by `action` |
| `docker.pull` | Validated image pull using its `reference` input |
| `docker.terminal`, `swarm.terminal` | Session lifecycle selected by `operation` |

Command templates substitute declared inputs into an argument list, not a local
shell command string. SSH quotes those arguments for the remote shell. The first
argument must be a fixed executable. These definitions are trusted: choosing a
shell/interpreter explicitly still gives the configured code its normal authority.
Command output modes are `json`, `json_lines`, `text`, and `agent_json`; results are
bounded to 2 MiB. Specialized executors accept their own registered actions, not
arbitrary new workflow names. Consult their bundled YAML for exact input schemas.

Swarm job mount profiles are `docker_socket`, `host_metrics`, or `none`. All-node
jobs use `all_nodes: true` with string `node_id` (including `all`); single-node jobs
use `type: string` with `pattern: '[a-z0-9]{12,64}'`. `all_nodes` with `write` is rejected. All-node reads have bounded
fan-out and return per-node results/errors. Setting operation-level
`on_demand: true` makes the normal view manual; detail operations and environment
summaries cannot use on-demand operations.

## Views and the UI renderer

A view combines an operation with a generic presentation. It can be a table,
a card overview, or a detail/creation workflow. Views are reusable definitions at
the file's top level or in an adapter. Pages bind view instances to targets, and
targets select page templates with `pages: [...]`. View blocks can also appear on
cross-target pages. See [pages and views](PAGES_AND_VIEWS.md) for the complete
composition, standalone form and refresh contracts.

```yaml
views:
  asset_inventory:
    title: Assets
    operation: assets.list
    rows: items
    columns:
      - {label: Name, value: name, truncate: true}
      - label: State
        value: state
        badges: {ready: active, failed: destructive}
      - label: Size
        value: '$string($round(bytes / 1000000, 2)) & " MB"'
        sort_value: bytes
        optional: true
    details:
      operation: assets.inspect
      row_id: id
      input: id
      title: name
      fields:
        - {label: Name, value: name}
        - {label: Attributes, value: attributes}
```

This fragment requires matching `assets.list`/`assets.inspect` operations and a
target enabling its standard page with `pages: [asset_inventory]`, or a page with
`type: view`, `view: asset_inventory` and an explicit `target`. The
[full HTTP example](examples/http-environments.yaml) uses the same pattern for an
`applications` view with all required operation definitions.

| View field | Behavior |
| --- | --- |
| `title` | Reusable UI heading; also the implicit standard page title |
| `operation` | Inventory/overview operation ID |
| `rows` | JSONata selecting table records, default `$` |
| `columns` | Ordered table columns |
| `manual` | Do not automatically collect ordinary inventory on entry |
| `selector` | Resource selector mapping: lookup operation, input binding, labels and JSONata row/value/text expressions |
| `details` | Detail operation, identity mapping and fields; the page instance supplies its route |
| `cards`, `panels` | Reusable overview presentation |
| `environment` | Cards contributed to the combined Environments page |
| `actions`, `workflow` | Action controls and optional source/lifecycle forms |
| `children`, `related` | On-demand expanded rows / associated-resource sections |

`description` is forwarded to the frontend but is not a universal page subtitle.
Not every forwarded metadata field has visible behavior in every renderer mode.

### Columns, details, and overview panels

Column `value` is a JSONata expression evaluated against **one selected row**.
`sort_value` optionally provides a raw numeric/string sorting key, independent of
formatted text. `badges` maps exact returned strings to `active`, `muted`, or
`destructive`. `truncate` shortens long values visually. `optional` starts a column
hidden; `optional_by_provider` can override that per provider.

The first visible column links to details when the row has `details.row_id`.
`details.input` names the backend argument receiving that ID; `details.title` is a
dotted result path. Detail `fields` use JSONata against the complete detail response.
Nested values can be expanded in the shared structured-value inspector.

Ordinary tables search all mapped columns before frontend sorting and pagination.
Page-size choices are 10, 25, 50, 100, and 250. Density, hidden columns, and main-table
page size are browser preferences, not configurable system defaults. These controls
do not implement upstream pagination: the operation still fetches its configured result.

View-level `cards` calculate `value` and optional `caption` against the whole
response. A `view` destination links within that target when enabled. Built-in
overviews use `tone` names such as `mint`, `blue`, `purple`, and `amber` for styling.
`panels` declare `title`, `view`, JSONata `rows`, `row_id`, `columns`, and optional
`wide`. Panel column `tone` is a JSONata expression that can return `destructive`.
These overview cards differ from the `environment.cards` schema below.

Current collection inputs are intentionally limited: automatic inventory takes no
inputs except the renderer's supported `node_id` picker; a detail page supplies its
one declared identity argument. Arbitrary multi-input search forms should use an
action/workflow rather than assuming generic inventory filters exist.

### Three different expression mechanisms

| Location | Mechanism | Example |
| --- | --- | --- |
| Rows, values, captions, summary tones, related inputs | JSONata | `$count(items[status = "healthy"])` |
| Request/command templates | Declared input substitution | `/applications/{id}` |
| Workflow `bind`, `needs`, `disabled`, `when` keys | Dotted context paths | `form.name`, `results.preview.digest` |

Workflow `when`/`locked` rules compare values for exact equality. They are not
JSONata conditions. A workflow `bind` value is a context path, not an arbitrary
expression. Quoting expressions in YAML helps preserve punctuation, colons, and strings.

## Environment summaries

The home route `#/environments` gathers summaries from all configured targets.
An enabled view opts in using `environment.cards` and its existing operation:

```yaml
environment:
  cards:
    - {label: Applications, value: '$count(items)'}
    - label: Unhealthy
      value: '$count(items[status != "healthy"])'
      caption: '"Current inventory"'
      tone: '$count(items[status != "healthy"]) > 0 ? "destructive" : null'
      view: applications
```

`value`, `caption`, and `tone` are JSONata evaluated against the **entire operation
result**. `view` is an optional destination view ID, not an expression.
A `destructive` tone highlights the value. Current environment cards do not offer
arbitrary color palettes or chart types. Captions describe returned data; historical comparison requires the operation
to supply historical data.

Summary operations must have no inputs in their bindings and cannot be manual or
on demand. Use inexpensive reads: the core does not independently prove a custom
operation is read-only. Enabling a summary explicitly allows its operation to run
on page entry or refresh.

Collection is bounded to four concurrent requests across cards, with a 15-second
client timeout per request. Refresh can be global or per environment. There is no
background polling. Client cancellation does not guarantee cancellation of remote
work already in progress. Built-in summaries do not start host metrics/volume jobs.

| Status | Meaning |
| --- | --- |
| Checking | At least one summary is pending |
| Loaded | All configured summaries succeeded; not a workload-health guarantee |
| Partial | Some summaries succeeded and some failed |
| Unavailable | All attempted summaries failed; not a definitive host reachability test |
| No summary | No eligible summary configured; workspace links remain available |

Standalone summaries are supplied by enabled Compose and image views.
Swarm's `overview` view supplies service/node/stack/replica summaries. Container
inventory has no automatic environment summary because Swarm collection requires
a node selection and may launch jobs. The same custom view can summarize
multiple HTTP or SSH environments without JSX changes.

## Pages, templates, and composition

[![A page composes reusable views, independent forms and data blocks, binds them to explicit targets, and calls operations through adapters.](site/assets/diagrams/page-composition.svg)](site/assets/diagrams/page-composition.svg)

Top-level `pages` is the common presentation system, not a separate read-only
dashboard feature. Pages arrange ordered `blocks`:

| Block type | Purpose |
| --- | --- |
| `view` | Instantiate reusable management UI on an explicit target |
| `form` | Run a standalone workflow on a target without a reusable view |
| `metric`, `chart`, `table` | Transform and display named read-source results |
| `group` | Arrange nested blocks with an independent layout |

A page defines its title, optional description, `layout`, `blocks`, optional
`sources` and `refresh_interval`. Page navigation hints are `group`,
`group_by_provider` and `icon`; they belong on page templates, not view definitions.
Use `target: $target` in target-bound templates and concrete target IDs in global
pages. Environments expose global pages with their own `pages` lists.

View/form blocks can declare `refresh: [source-name, view-block-id]`. After a
successful action, those destinations reload; ordinary view write actions also
reload their own inventory. Sources and view block IDs must be distinct. Reads
remain permission-checked and manual collectors stay on demand unless explicitly
selected by the action's refresh list.

Read [pages and reusable views](PAGES_AND_VIEWS.md) for composition, forms, routing
and refresh; [custom pages](CUSTOM_PAGES.md) for data blocks and layouts; and the
[operations dashboard preset](../configurations/operations-dashboard.yaml) for a
multi-target data page.

## Actions and workflows

### Table and detail actions

```yaml
actions:
  - label: Restart application
    operation: applications.restart
    icon: restart
    help: Ask the application API to restart the selected application.
    row: {id: id}
    confirmation: Restart this application? Expect a brief interruption.
    variant: destructive
```

This example maps the row's `id` to backend input `id`. Other required inputs from
the operation schema appear in the shared action form. `row` values are direct
record keys, not JSONata or dotted paths. `detail: true` places an action in detail
view instead of its list location. Without `row` or `detail`, it is a page-level action.

| Action field | Behavior |
| --- | --- |
| `label`, `icon`, `help` | Visible/accessibility label, icon, tooltip |
| `confirmation` | Shared confirmation modal before submitting |
| `variant` | Button style: usually `outline` or `destructive` |
| `immediate` | Execute directly; do not use for actions requiring confirmation |
| `output: json` | Full JSON inspector, unmasked |
| `output: FIELD` | Display the named result field as text |
| `output: '$'` | Show the serialized whole result in the ordinary action renderer |
| `presentation: {placement: row, viewer: json}` | Inline result beneath the originating row; also supports `page`/`dialog` and `structured`/`text` |
| `result: replace` | Replace displayed inventory with action result |
| `back` | Return to the list after a detail action |
| `visible_when` | JSONata against a list row; hide an irrelevant action |
| `enabled_when` | JSONata against a list row or detail response to enable/disable its action |
| `disabled` | Direct row key whose truthy/nonempty value disables the row action |
| `requires` | Dotted result path required for showing a detail action |
| `hidden` | Hide action from ordinary controls (for supporting operations) |

See [action output placement and viewers](ROW_ACTION_OUTPUTS.md) for stable row
identity requirements, loading/error behavior, examples and placement restrictions.

Action icons currently include `json`, `play`, `stop`, `pause`, `restart`, `trash`,
`plus`, `tag`, `edit`, `terminal`, `logs`, `activity`, `network`, and `settings`.
The `terminal` configuration object wires a view to the session renderer;
use existing container/task definitions as the reference for its operation IDs and
identity mapping. An icon alone does not enable a terminal.

Confirmations and disabled controls are UI behavior, not extra backend authorization.
Executors must validate destructive inputs and enforce their own prerequisites.

### Workflow forms

A `workflow` uses a dedicated create/detail page for coordinated forms. Source
settings and lifecycle actions can be separated using named `sections`.

```yaml
workflow:
  create_label: New item
  defaults: {name: ''}
  sections:
    - {id: source, title: Source}
    - {id: deployment, title: Execution}
  fields:
    - key: name
      label: Name
      required: true
      changes_source: true
      section: source
  actions:
    - label: Save
      operation: items.save
      bind: {name: form.name}
      validate: true
      open: name
      reload: true
      primary: true
      section: source
```

This is a schema illustration; `items.save` must be defined before use.
`create_only: true` limits the workflow to creation. Without it, details can render
the workflow. `defaults` are merged with the current detail entry to initialize the
form. `summary` fields use JSONata against the entry. `readout` can display an entry's
text field or a downloadable base64 field; see config/secret view definitions.

Workflow field options:

| Field | Meaning |
| --- | --- |
| `key`, `label`, `section` | Form key, visible name, section ID |
| `type` | Native input type or `textarea`, `select`, `checkbox`, `file`, `selection` |
| `required`, `description`, `rows` | Validation hint, explanatory text, textarea height |
| `choices` | For select: mapping of stored values to labels |
| `when` | Equality rules against context paths; visibility |
| `locked` | Equality rules against context paths; disable editing |
| `changes_source` | Mark dirty and invalidate stored operation results |
| `reset`, `reset_results` | Merge reset values into the form; discard named stored results when reset is applied |
| `source`, `warnings`, `item_label`, `empty`, `limit` | Context paths/options for a selection list |

File inputs encode up to 500 KiB as base64. Selection fields return selected item
objects; specialized executors validate them. Sections must match fields/actions'
`section` values. Without sections, omit the `section` key on fields/actions too.

Workflow action options:

| Field | Meaning |
| --- | --- |
| `bind` | Input-name to dotted context-path mapping |
| `values` | Fixed input values |
| `when` | Equality visibility rules |
| `validate` | Require visible required fields and mark saved form clean after success |
| `clean` | Disable until source changes have been saved |
| `store` | Store result under `results.NAME` |
| `needs` | Require a present context value, e.g. preview digest |
| `disabled` | Disable if the context path has a present value |
| `confirmation` | Fixed confirmation text |
| `confirmation_by` | Choose text using `field` path and `choices` mapping |
| `output`, `success` | Display a named result field, or a success message |
| `reload`, `back`, `open` | Reload details, return to inventory, or open the created item's input ID |
| `reset` | List of form keys to restore from defaults after success |
| `primary`, `variant`, `help`, `icon` | Presentation |

The context contains `form`, original `entry`, boolean `creating`, stored `results`,
and `provider`. Hidden form fields are omitted from form-bound inputs. Workflow
`output` is a named field; unlike ordinary actions, it is not a special JSON
inspector switch. Built-in stack/Compose workflows require preview digests in the
backend as well as in their UI; copying `needs` alone does not implement that guarantee.

## Related resources and child rows

`related` renders associated resources on workflow detail pages. `children` renders
expandable inventory rows and child sections on ordinary details. Both use the
shared resource renderer and declare their own operation:

```yaml
related:
  title: Application resources
  operation: applications.resources
  inputs: {id: id}
  sections:
    - title: Containers
      rows: containers
      row_id: Id
      open: true
      columns:
        - label: Name
          value: '$join(Names, ", ")'
          view: containers
          row_id: Id
        - {label: State, value: State}
```

Related `inputs` values are JSONata against the parent entry. Each section selects
rows from the related operation's result. Column `view` and `row_id` link to a
destination only when that view is enabled. `route_prefix` supports special
routes such as terminal identities; `link_when` is JSONata against the child row.
Sections can declare nested `children` using the same model. Related collection
runs when its detail section or expanded row mounts and on explicit refresh.
Avoid expensive operations here because these sections are not inherently manual.

Related tables provide their own search/sort/paging. Unlike main-table columns,
the current related renderer sorts displayed mapped values; `sort_value` does not
supply an alternate key there. See the built-in Compose and stack definitions for
real associated-resource schemas.

## A complete HTTP integration

[examples/http-environments.yaml](examples/http-environments.yaml) is a complete,
loadable system configuration containing:

1. Local Docker with built-in views.
2. Staging and production API targets reusing one custom view.
3. List/inspect/restart HTTP operations and typed inputs.
4. A table, detail page, JSON inspector, confirmation action, and environment cards.

Its upstream API contract is:

```text
GET  /applications              -> {"items": [application, ...]}
GET  /applications/{id}         -> application
POST /applications/{id}/restart -> successful JSON response, or empty success response
                                  body: {"reason": "operator-entered text"}
```

An application record looks like:

```json
{
  "id": "website",
  "name": "Website",
  "status": "healthy",
  "version": "1.4.2",
  "owner": "Platform team"
}
```

This contract is illustrative; Declarack does not supply the example upstream APIs.
Adapt paths and JSONata to your real API. No new adapter is needed for these HTTP
calls. The restart button sends the configured request; the upstream implements
what “restart” actually does.

## Settings editing and storage

The Settings page reads saved database documents and validates proposed YAML,
and can test a target connection. Writes require the revision returned by the last
read. A conflict requires reloading rather than overwriting another change.

### What can be edited in Settings today?

Target definitions can change through Settings, subject to storage permissions and
normal validation. Changes to top-level `operations`, `views`,
`integration_templates`, and `auth` are rejected by `FileSettings.validate`. This restriction applies
to the existing single-document editor, validation, connection testing, and saving
in **all three storage modes**. Folder-backed **New file** instead validates the
full merged model and supports new execution/UI definitions; see the
[folder guide](CONFIG_FOLDERS.md).

Execution and UI definitions can still be changed in the source file/folder
through deployment, then applied using a reviewed source import (or startup
force-load). Folder-style documents also allow these changes through reviewed GUI edits. Authentication
and legacy-workspace changes require restart/redeploy. “Configuration alone” means no Python/JS changes; it does
not currently mean every definition can be changed through the browser editor.

The restriction is an implementation guardrail, not a YAML requirement. Custom
operations may execute privileged commands or requests using the application's
credentials. Authentication and some legacy-workspace globals are initialized at
startup rather than safely hot-reloaded. A future full-config editor would need
explicit lifecycle/restart behavior and broader validation. Target editing is also
privileged; the present division is not a complete security boundary or per-user
permission system. The current code does not offer a toggle to lift this restriction.

### File storage

`DECLARACK_CONFIG_STORE=file` (default) selects a local import/publication source.
`DECLARACK_CONFIG` can name a file or folder. First startup imports it into the
shared database. GUI editing defaults to enabled; `DECLARACK_CONFIG_EDIT=0` makes
it read-only. A read-only source mount is sufficient for database-only saves.

After external changes, use **Review import from files → Import & activate**, or
explicitly enable `DECLARACK_CONFIG_FORCE_LOAD=1` for startup imports. To publish
GUI changes to local files during activation, enable
`DECLARACK_CONFIG_WRITE_BACK=1`. Only this mode requires a writable directory
mount, even for a single file, so atomic replacement can work. Both flags default
to off. See [publication conflicts and recovery](STORAGE.md#active-system-configuration).

### GitHub storage

`DECLARACK_CONFIG_STORE=git` configures a single-file GitHub source with
`DECLARACK_CONFIG_GIT_REPO`, `DECLARACK_CONFIG_GIT_BRANCH`,
`DECLARACK_CONFIG_GIT_PATH` and a mounted `DECLARACK_CONFIG_GIT_TOKEN_FILE`.
GUI edits still save database revisions. **Publish to source provider** creates a
branch, commit and pull request; it does not merge the PR or activate the database
revision. Import the updated source explicitly or deploy it with startup force-load.
This provider is GitHub-specific; application stack Git sources are a separate feature.

### Swarm config storage

`DECLARACK_CONFIG_STORE=swarm` uses `DECLARACK_CONFIG_SERVICE`,
`DECLARACK_CONFIG_SOCKET` and `DECLARACK_CONFIG_MOUNT` for a single-file Swarm
config source. GUI saves stay in the database. Explicit source publication creates
a versioned Swarm config and updates the service attachment, which can redeploy
the controller. Publication does not update the active database pointer. Keep the
external service specification aligned and retain the database volume. Automatic
`WRITE_BACK` is limited to local file/folder sources.

### Configurable setup forms

`configuration_forms` defines shared workflow forms. Core forms configure check
selection/editing and notification selection/editing; adapters contribute service
forms, and installation YAML can replace them or add notification templates.
See [check setup](ENVIRONMENTS_AND_CHECKS.md#guided-check-setup) and
[notification forms](NOTIFICATIONS.md#configurable-service-forms) for the contracts.
Forms never bypass backend input validation, administrator access or reviewed saves.

## Authentication and credential files

Connection credentials and optional first-account bootstrap use
[named credential profiles](CREDENTIALS.md), including mounted-file references.
The GUI manages profiles under Settings → Credentials and database login accounts
under Settings → Users.

```yaml
auth:
  provider: local
  bootstrap_credential: declarack_login
  session_hours: 8
credentials:
  declarack_login:
    type: basic
    username: admin
    password:
      file: /run/secrets/declarack_admin_password
```

Installation authentication uses database-backed local users and cookie
sessions. `provider` defaults to `local`; `bootstrap_credential` optionally selects
a basic profile used only when the users table is empty. `session_hours` defaults
to 8 and accepts integers from 1 to 168. Without a bootstrap profile, use
`DECLARACK_ADMIN_USERNAME` (default `admin`) and either `DECLARACK_PASSWORD_FILE`
or `DECLARACK_PASSWORD` to seed the first account. Later changes to those inputs
do not rotate existing passwords, and an absent bootstrap password mount does
not prevent existing users from signing in.

Optional `auth.anonymous: {roles: [public_status], pages: [status]}` enables
explicit public dashboards. An optional `checks: [check_id]` list publishes
selected check status/history, and can be used alone without roles/pages.
Anonymous access is disabled when omitted. See
[anonymous dashboard permissions](AUTHORIZATION.md#anonymous-dashboards) for
validation, fixed-source restrictions and a complete example.

Settings → Users manages database accounts separately from YAML. The
protected Administrator role has full access; configured roles grant operations
on specific targets. Users can have multiple roles. See [role permissions](AUTHORIZATION.md).
HTTP Basic Auth is unsupported;
migrate `provider: basic` / `credential` to `provider: local` /
`bootstrap_credential`, and migrate clients to cookies and CSRF headers. See
[administrators, recovery, sessions and TLS](USERS_AND_TLS.md) for the complete
contract, deployment examples and upgrade steps.

A credential file must contain one nonempty value; a trailing newline is accepted,
embedded newline/NUL is not. Secret references are filesystem paths, not Docker
secret names or automatic Docker API lookups. Mount the secret first:

```yaml
# Deployment Compose/Swarm fragment, not system YAML.
services:
  declarack:
    secrets: [declarack_admin_password]
secrets:
  declarack_admin_password:
    external: true
```

This fragment assumes the external Swarm secret already exists. Standalone Compose
has its own file-backed secret mechanism; standalone Docker Engine does not provide
Swarm secret/config resources. View bindings enforce that distinction.

Bearer tokens, SSH keys/known-hosts, outbound HTTP Basic credentials, administrator
bootstrap profiles, and the GitHub Settings token are
separate credentials with separate purposes. Ordinary target metadata sent to the
renderer excludes connection settings, but authenticated Settings reads show the
system YAML. JSON inspection intentionally shows the full unmasked resource data.
Treat the system YAML and Settings editor as administrator interfaces. Credential
rotation is not file-watched. Connection credentials that are cached require
activation/restart; existing login accounts require an account password reset.
Inline bootstrap profile values remain in configuration history and exports.

## Runtime environment variables

`DECLARACK_CONFIG_FORCE_LOAD` and `DECLARACK_CONFIG_WRITE_BACK` accept `0` or `1`
and default to `0`; see [database configuration](STORAGE.md#active-system-configuration).


These configure the process/deployment, not arbitrary interpolation in system YAML.

| Variable | Default / purpose |
| --- | --- |
| `DECLARACK_CONFIG` | Unset: generated local target; set: load a system YAML file or merged config folder |
| `DECLARACK_ADAPTER_DIR` | Extra adapter root, default `/etc/declarack/adapters` when loading configured targets |
| `DECLARACK_ADMIN_USERNAME` | `admin`; first-account username when no bootstrap profile is selected |
| `DECLARACK_PASSWORD_FILE` | Mounted first-account password file; choose this or `DECLARACK_PASSWORD` |
| `DECLARACK_PASSWORD` | First-account password fallback; bootstrap only, ignored once users exist |
| `DECLARACK_TLS` | `off`; native TLS modes `files` or `self-signed` |
| `DECLARACK_TLS_CERT_FILE` | Certificate PEM path, required only with TLS `files` |
| `DECLARACK_TLS_KEY_FILE` | Unencrypted private-key PEM path, required only with TLS `files` |
| `DECLARACK_TLS_HOSTS` | `localhost,127.0.0.1`; comma-separated self-signed DNS/IP SANs |
| `DECLARACK_TRUSTED_PROXIES` | Empty; explicit immediate-proxy IP/CIDR list, honoring one proto/client hop |
| `DECLARACK_MODE` | `demo` enables demo data; cannot combine demo with an explicit config file |
| `HOST` | Python default `127.0.0.1`; runtime image sets `0.0.0.0` |
| `PORT` | `8080` for HTTP, `8443` for native TLS; explicit value overrides |
| `DOCKER_SOCKET` | `/var/run/docker.sock`; generated target and settings-socket fallback |
| `DECLARACK_DATA` | `/data`; default SQLite database and local working files/locks |
| `DECLARACK_DATABASE_URL` | Optional SQLite or PostgreSQL connection URL |
| `DECLARACK_DATABASE_URL_FILE` | Mounted single-line URL file; mutually exclusive with the URL variable |
| `DECLARACK_STACK_ROOT` | `/stacks`; mounted application source-folder root |
| `DECLARACK_COMPOSE_HOST_ROOT` | Unset; opt-in mapping for viewing reported host Compose files |
| `DECLARACK_AGENT_IMAGE` | Empty; fallback image for Swarm jobs |
| `DECLARACK_HOST_METRICS` | Enabled only by `1`; fallback flag for Swarm metric jobs |
| `DECLARACK_HOST_DISK_PATH` | `/etc`; fallback worker-host path for disk measurement |
| `DECLARACK_WORKER_SOCKET` | `/var/run/docker.sock`; fallback worker-host Docker socket |
| `DECLARACK_CONFIG_STORE` | `file`; alternatives `git`, `swarm` |
| `DECLARACK_CONFIG_EDIT` | GUI document editing defaults to enabled; `0` disables it |
| `DECLARACK_CONFIG_SOCKET` | Defaults to `DOCKER_SOCKET`; manager connection for Swarm Settings storage |
| `DECLARACK_CONFIG_SERVICE` | Required Swarm service ID/name for Swarm Settings storage |
| `DECLARACK_CONFIG_MOUNT` | Defaults to `DECLARACK_CONFIG`; service config attachment path |
| `DECLARACK_CONFIG_GIT_REPO` | Required `owner/repository` for GitHub storage |
| `DECLARACK_CONFIG_GIT_BRANCH` | `main` |
| `DECLARACK_CONFIG_GIT_PATH` | `dashboard.yaml`, relative to the GitHub repository |
| `DECLARACK_CONFIG_GIT_TOKEN_FILE` | Optional mounted GitHub Settings credential |

Explicit Docker targets require a `socket` or `ssh_tunnel`; they do not inherit a
missing socket from `DOCKER_SOCKET`. Per-target `agent_image`, `host_metrics`,
`metrics_disk_path`, `worker_socket`, and `stack_root` override runtime fallbacks.
Set worker options explicitly on each Swarm target when their requirements differ;
one target never supplies runtime defaults for another target.

`DECLARACK_COMPOSE_HOST_ROOT` applies to local Docker targets; tunneled targets
require an explicit `host_root`. A local mount cannot read another server's
filesystem. On native Linux, the optional deployment override maps `/` read-only
to `/mnt/host`. Docker Desktop/macOS uses `/Users` to `/mnt/host/Users` instead.
See [host source viewing](../README.md#view-existing-compose-files-from-the-host)
and the two `compose.host-files*.yaml` overrides. Viewing a file neither imports it
as deployment source nor changes the Compose project.

Deployment-only names in `compose.yaml`, such as `DECLARACK_STACKS_DIR`, are Docker
Compose substitution variables, not separately read backend environment variables.
Registry/build secrets belong to the image build workflow, not the system YAML.

## Application sources and persistent state

The system config selects connections and capabilities; saved application sources
are separate. Keep the data volume when you rely on GUI-managed sources.

| State | Current storage |
| --- | --- |
| Stack source metadata, last deployment/commit and legacy encrypted PATs | Target-scoped documents in the shared database |
| Legacy PAT encryption key | Binary document in the same database |
| Saved Compose source definitions and inline YAML | Target-scoped database documents; working YAML materialized locally |
| Administrators, hashed sessions, login limits, checks, operation records and configuration revisions | Framework database tables |
| Native TLS identity | Generated files under `<DECLARACK_DATA>/tls`, or external certificate/key mounts; outside database transfer |
| Mounted-folder source files | Configured/mounted `stack_root`; external to the database |
| Table density, columns, main page size | Browser local storage |
| Terminal sessions and inventory snapshots | In-memory/session state |

SQLite defaults to `/data/state.sqlite`; PostgreSQL can be selected through
`DECLARACK_DATABASE_URL` or `DECLARACK_DATABASE_URL_FILE`. See
[database storage and migration](STORAGE.md) before upgrading an existing data
volume. The import preserves historical source records and credential keys.

Every target has its own logical database scope keyed by target ID. There is no
default-scope alias for configured targets. Detail/workflow links use page-instance routes; see
[the breaking page/view migration](PAGES_AND_VIEWS.md#breaking-configuration-change). Renaming target IDs does not automatically move stored records.

Swarm sources support inline YAML, mounted folders, general HTTPS/SSH Git sources
with branch/tag/commit refs. General Git stores credential references. The
GitHub-tag creation/PAT editor is removed; legacy records remain historical data.
See [source retrieval and credentials](REGISTRIES_AND_GIT_SOURCES.md) for exact
storage, authentication and deployment behavior.

Standalone Compose currently supports saved inline and mounted-folder sources;
general Git source setup is currently a Swarm-stack feature. Reported Docker Compose
file paths are discovery metadata until explicitly viewed through `host_root` or
saved as a source. Lifecycle actions require saved sources and fresh preview digests.

Swarm config-backed **system settings** do not make all Declarack application state
stateless. GUI-managed stack sources/PATs and saved Compose sources still need a persisted
database. External source management can reduce that state, but the current
implementation does not reconstruct all saved source metadata from Swarm configs.

## Adapter packages and extension boundaries

Built-in packages are discovered under `/app/backend/adapters` in the image.
Configured installations can also load packages from the optional extra root.
Each package has a manifest, trusted Python entrypoint, and optional YAML files:

```yaml
id: inventory
api_version: 1
entrypoint: adapter.py:register
depends_on: [http]
operations: [operations.yaml]
views: [views.yaml]
pages: [pages.yaml]
configuration_forms: [forms.yaml]
```

The package may register reusable connections/executors; YAML lists define named
operations, reusable views and optional page templates. Dependencies load first. Duplicate IDs, unknown dependencies,
cycles, invalid package-relative paths, and unsupported API versions fail startup.
Packages run in the server process; mounting one is equivalent to deploying trusted
application code. There is no browser plugin installer or automatic dependency installation.

| Desired change | Configuration sufficient? |
| --- | --- |
| Add another existing connection type | Yes, with needed mounts/credentials |
| Reuse a view on several targets or pages | Yes, bind separate `type: view` instances |
| Combine management UI and charts on a page | Yes, mix view/form/data blocks |
| Add an HTTP list/detail/action integration | Yes, using `http.request` |
| Change columns, JSONata, summaries, supported forms | Yes, new unique view definitions |
| Add a command through SSH or a Swarm job | Usually, within that executor's contracts |
| Add a new transport/execution protocol | Adapter code |
| Add coordinated durable workflows | Usually adapter/backend code |
| Arrange supported blocks and nested groups | Yes, page layout configuration |
| Add a new chart type or unsupported UI block | Generic renderer work |
| Add continuous analytics ingestion/scheduling | Not implemented by these settings |
| Configure roles and target operation grants | Yes, see [authorization](AUTHORIZATION.md) |
| Add SSO or per-resource argument constraints | Not implemented |

See [ARCHITECTURE.md](../ARCHITECTURE.md), [action coverage](DOCKER_ACTIONS.md), and
bundled adapter YAML for resource-specific execution schemas. This guide describes
implemented behavior; architectural aspirations are not additional config fields.

## Troubleshooting and current limits

| Symptom | Check |
| --- | --- |
| Duplicate identifier | Custom names must not collide with built-ins; use a prefix such as `acme.assets` |
| Unknown/incompatible operation | Enabled view must have matching bindings for the target's provider and connection |
| Expected standalone configs/secrets | Those are Swarm resources; use Compose/application source files for standalone |
| Missing file or socket | Path must exist inside the running container with appropriate access |
| SSH prepare fails | Identity/known-hosts paths must be existing files; verify host/user/port |
| HTTP upstream fails | Check the final base URL + path, JSON response shape, HTTPS token use, and redirects |
| Environment summary absent | Instantiate the view through a page and define `environment.cards`; no inputs/manual/on-demand operation |
| JSONata result empty | Confirm expression context: whole response vs selected row vs detail entry |
| Settings rejects custom definitions | Edit through deployment and restart; the Settings restriction is deliberate |
| File Settings cannot save | Enable editing and mount the enclosing writable directory |
| Git change not reflected in UI | PR creation does not deploy it; deliver the merged file and redeploy |
| Swarm Settings rollback/redeploy surprises | Keep external service/stack config attachment declarations aligned |
| Volume sizes/host metrics not automatic | Collection is deliberately manual; Swarm needs a usable agent image |
| Saved sources disappear after redeploy | Persist the correct target data directory and preserve target IDs |

The core validates many references and argument schemas, but it is not a complete
JSON Schema validator for all YAML/UI keys. Unknown or unsupported UI fields may be
ignored. Test custom integrations against representative responses and review the
executor's behavior before enabling actions. There is no arbitrary JS/Python
expression evaluator embedded in system YAML; use the supported JSONata mappings,
input templates, and registered execution mechanisms.

See [Targets, environments, and persisted checks](ENVIRONMENTS_AND_CHECKS.md) for grouping connections and scheduled monitoring.

See [Portainer parity review](PORTAINER_PARITY.md) and [volume browsing / multi-target batches](VOLUME_BROWSER_AND_BATCHES.md).

See [framework workflow extensions](FRAMEWORK_WORKFLOWS.md) for typed JSON, JSONata initialization/payloads, previews and embedded resource editing.

## Table tools and dashboard charts

Views and page panels support configured filters and filtered CSV/JSON exports.
Views can opt row actions into reviewed bulk execution. Custom pages can define
line/bar charts and browser-driven refresh intervals. See the complete
[tables, bulk actions and charts reference](TABLES_BULK_AND_CHARTS.md) for schemas,
examples, execution guarantees, and limits.

See [integration templates and dynamic form options](TEMPLATES_AND_DYNAMIC_FORMS.md) for the Add integration workflow, adapter-owned presets, dependent dropdowns and validation.

## Generic resource capabilities

See [resource selectors, terminal sessions, file trees and input constraints](GENERIC_CAPABILITIES.md) for their schemas, adapter responsibilities and pre-release migration notes.

### Container detail actions

The built-in local-container detail page includes start, stop, restart, remove,
pause/resume, rename, terminal, metrics, logs and JSON inspection. Lifecycle
actions retain their confirmation dialogs. Removal returns to inventory and
retains volumes; stop the container first. “Restart” restarts the same container;
it does not reset its files or recreate it. In Swarm, these are manager-engine
local containers, not cluster-wide task management.

Detail actions use `detail: true` with the same operation and row-input mapping
as inventory actions. Their `enabled_when` expression receives the inspect
response (for Docker, `State.Status`), whereas inventory actions receive the list
row (`State`). Unavailable or invalid conditions disable the button.

### Inventory scope and action placement

Container and network tables show the connected engine in standalone mode. In
Swarm, they collect **node-local inventories across all nodes by default**, with a
node selector, a Node column and partial-failure reporting. Collection uses
short-lived jobs from `agent_image`; every selected node must be able to run that
image and mount its Docker socket. Offline, drained, unsupported or inaccessible
nodes report errors; missing nodes are not represented as empty inventories.
Declarack helper containers are excluded. Results are collected snapshots, not
an atomic cluster-wide view; large responses retain the helper's explicit output
limit and fail visibly rather than silently dropping rows.

Containers and local networks have node-qualified selection identities. Overlay
networks can appear once per reporting node: those are sightings of the same
Swarm-scoped network, not separate overlay definitions. Network inspection is
pinned to the row's node, so endpoint information is local to that node. Network
creation and mutation still use the connected manager. Removing a Swarm-scoped
overlay affects the whole Swarm, not just one node. Manager-local detail links
and lifecycle actions are shown only for manager-engine rows. Worker containers
have inline inspection; running service task containers also have the existing
Swarm-relay terminal action. Worker-local standalone containers currently have
inspection only. Changing a Swarm service's task container directly is transient;
Swarm may reconcile it. Use service actions for the desired workload state.

Services, tasks, nodes, configs and secrets use the manager's Swarm API. Volumes
are inventoried and addressed per node, including the same volume name on
different nodes; volume size collection remains an explicit additional action.
Images and disk usage remain standalone-engine views. Image sizes are local,
uncompressed sizes and use MB/GB. **Pull image** is the page-level creation action;
**Tag image** edits an existing row. Image and network detail pages now expose
the applicable management actions as well as inspection.

Non-destructive row forms without a confirmation (for example image tagging)
open beneath that row using the same stable identity as inline inspection.
Sorting and paging preserve that association; returning to the row reveals its
open form. Confirmation-based writes keep their modal dialogs. Page actions stay
in the toolbar and keep text labels; row actions use accessible icon buttons and
hover descriptions. `visible_when` is a generic JSONata expression evaluated
against each list row; it hides irrelevant actions. `enabled_when` keeps an action
visible but disabled when it is inappropriate for the current state. These are UI
affordances, not authorization checks; adapters still own execution scope and
validation. Service replica counts display running/desired (for example `1/2`),
with under-replicated counts highlighted and unavailable counts shown as `—`.

Automatic environment summary cards no longer query the container inventory:
all-node collection has node inputs and can launch helpers. Use the Swarm overview
or an explicit custom page source with `node_id: all` when the collection is wanted.
Existing custom pages calling `containers.list` or `networks.list` on a Swarm must
supply `node_id` (a node ID or `all`) and map `nodes.result.items`; standalone calls
still return the normal Docker array. Existing overrides of these built-in
views must adopt the new node-qualified selection and inspection mappings.

## Roles and operation permissions

Top-level `roles` define explicit operation grants per target. Account role IDs
are stored with users, independently of configuration. Saved role edits apply on
activation; account assignment edits apply immediately and revoke sessions.
The protected `administrator` role cannot be redefined. See the
[authorization guide](AUTHORIZATION.md) for the schema, UI derivation, installation
permissions, defaults and deferred capabilities.

## Empty installations and AI setup

`targets: {}` is valid for initial setup. Definitions that reference targets must
still refer to existing IDs. Without an explicit configuration, a fresh installation
without a reachable Docker socket starts empty rather than adding an unreachable
Swarm target. Its home screen offers manual integration setup and authenticated
[MCP setup](MCP.md). Files drafted by an assistant use the normal reviewed save
and separate activation workflow.

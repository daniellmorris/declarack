# How configuration fits together

Declarack has one **active system configuration revision in the database**. It
contains YAML documents merged into one configuration. Files seed an empty
installation and remain explicit import/export sources. It describes connections, administration views and
execution. It is broader than a dashboard layout, and it is separate from the
Compose files used to deploy your applications.

## From deployment to the running system

[![Deployment selects a YAML source; the core validates against adapter definitions; activation updates the interface. Runtime state lives separately in the database.](../assets/diagrams/configuration-layers.svg)](../assets/diagrams/configuration-layers.svg)

| Layer | What you configure | Where it lives |
| --- | --- | --- |
| Deployment / bootstrap | Config source, database connection, mounts, process settings and mounted secrets | Compose or Swarm service specification and environment variables |
| System configuration | Targets, environments, navigation, pages, views, operations, batches, checks and auth references | Active database revision containing logical YAML documents |
| Adapter definitions | Connection types, executors and bundled pages/views/operations | Trusted adapter folders loaded at startup |
| Application sources | Compose YAML, Git repository/ref and deployment inputs | External folders/repositories or adapter source records |
| Runtime state | Check history, tracked runs, saved source metadata and configuration revisions | SQLite by default, or PostgreSQL |

The database owns both active configuration and runtime state. YAML source files
are no longer required for ordinary restarts after the initial import.
Browser preferences and transient sessions are separate again. An external database
does not enable multiple active controllers; one controller remains supported.
See [deployment](../guides/deployment.md) and [storage](../docs/STORAGE.md).

## Definitions reference each other

[![Environments group targets and expose pages. Targets enable page templates; pages bind reusable views, forms and sources to targets. Operations use adapters; roles, credentials, checks and batches reference the same definitions.](../assets/diagrams/configuration-references.svg)](../assets/diagrams/configuration-references.svg)

- **Target:** where you connect, and which page templates are enabled for that connection.
- **Environment:** a group of existing targets with page, fleet-tool and navigation
  placement. A target can belong to several environments or none.
- **Root:** the reserved environment named `root`, normally labelled Home. It owns
  links to installation-wide tools. It is not an inheritance parent for other
  environments, and it does not automatically contain every target.
- **Page:** a layout of reusable view instances, standalone forms, or data blocks.
  Target-bound templates use `$target`; global pages bind explicit target IDs.
  Read sources name targets and operations. Placing a page in an environment does
  not filter its bindings to that environment; it may query several environments.
- **Batch / fleet tool:** a reusable operation run across selected targets. If its
  `targets` list is omitted, eligible targets are inferred from environments that
  assign it. The UI limits selection to the current environment's targets and
  the batch's eligible list. Every inferred target must support the operation.
- **View and operation:** a view describes a resource view and its actions;
  named operations describe requests or commands, with provider bindings that
  select adapter execution. JSONata maps returned data into the view.
- **Check:** a scheduled connection test or safe read operation naming a target.
  It does not require that target to be visible in an environment.

Settings, the complete target inventory, checks and operation history remain
installation-wide. Root navigation can order, group, relabel or hide their links.
**Navigation visibility is not authorization.**

Root always exists. Without an `environments` section, Declarack also generates
one environment per target. With `environments: {}`, only root remains. Root
starts with no targets or batches and all custom pages unless its `pages` list is
explicit. Other environments default to empty target/page/batch lists. Explicit
`navigation` replaces that environment's generated links; it does not merge them.
The old page `top_level` field is not supported.

## A folder is one merged document

```text
config/
  00-targets.yaml
  20-dashboards.yaml
  30-fleet-tools.yaml
  40-environments.yaml
  50-checks.yaml
```

Files are discovered recursively and sorted by relative path, case-sensitively.
Folder names are organizational: they do not create environment scope or
namespaces. Mappings merge recursively; a later list, scalar or different type
replaces the earlier value at that key. Duplicate YAML keys inside a file fail
validation. Hidden files/directories and non-YAML files are ignored.

For example, a later `environments.engines.targets: [engine_b]` **replaces** an
earlier `[engine_a, engine_b]`; it does not append. Prefer one owning file per
environment so its complete definition can be edited through the form. See
[exact merge rules and limits](../docs/CONFIG_FOLDERS.md#exact-merge-rules).

## Complete example: two Docker targets

The [copyable YAML file](../examples/configuration-overview.yaml) uses bundled
Docker definitions; it needs no custom adapter, operation or frontend code.
Adapt the socket paths and mount both engines' sockets before use. Socket paths
are relative to the Declarack process/container, not your browser. The second
path is illustrative: this example does not create a remote tunnel or an engine.
Configure installation authentication through your deployment, such as
`DECLARACK_PASSWORD` or the supported mounted-secret configuration.

```yaml
# Adapt both socket mounts before use. Loading this file does not connect to them.
targets:
  engine_a:
    label: Engine A
    connection: docker_socket
    socket: /var/run/docker.sock
    pages: [containers]
  engine_b:
    label: Engine B
    connection: docker_socket
    socket: /run/engine-b/docker.sock
    pages: [containers]

pages:
  workloads:
    title: Workload overview
    sources:
      a: {target: engine_a, operation: containers.list}
      b: {target: engine_b, operation: containers.list}
    blocks:
      - id: engine-a-count
        type: metric
        title: Engine A containers
        value: $count(data.a)
        layout: {span: 6}
      - id: engine-b-count
        type: metric
        title: Engine B containers
        value: $count(data.b)
        layout: {span: 6}

batches:
  inventory:
    title: Collect container inventory
    operation: containers.list
    columns:
      - {label: Containers, value: '$count(result)'}

environments:
  root:
    label: Home
    pages: [workloads]
    navigation:
      - {item: environments, group: Workspace}
      - {page: workloads}
      - {item: targets, group: Administration}
      - {item: checks}
      - {item: operations}
      - {item: settings}
  engines:
    label: Docker engines
    targets: [engine_a, engine_b]
    pages: [workloads]
    batches: [inventory]
    navigation:
      - {page: workloads, group: Overview}
      - {batch: inventory, label: Collect inventory, group: Tools}

checks:
  engine_a_connection:
    title: Engine A connection
    target: engine_a
    every: 1m
```

What this produces:

| Location | Result |
| --- | --- |
| Home | Workload overview and the chosen installation-wide links; no target membership |
| Docker engines | Engine A and B workspaces, the shared dashboard, and Collect inventory |
| Workload overview | Separate container counts queried from both engines, regardless of where the page is opened |
| Collect inventory | On-demand reads from selected targets in Docker engines; each target returns its own result |
| Checks | An Engine A connection check scheduled every minute after activation |

The example connects to existing engines; it does not deploy containers. Engine B
has no scheduled check here. The connection check does not assert that every
container is healthy. Both target workspaces expose the bundled Containers view.
Loading/validating the YAML does not execute its inventory operations or checks.

For SSH fleets, use SSH targets with mounted identity and known-hosts files,
enable `host_metrics` / `ssh_commands`, and assign a metrics or confirmed command
batch to their environment. Use the complete [SSH fleet example](../docs/VOLUME_BROWSER_AND_BATCHES.md)
for those transport prerequisites and execution limits.

## The operator workflow

[![Edit a draft, validate the full merge, review source and effective differences, save a database revision, then activate to update the running system.](../assets/diagrams/configuration-editing.svg)](../assets/diagrams/configuration-editing.svg)

1. **Add connections:** use Settings → Add integration, or configure target YAML.
   Add integration creates a source fragment in an editable configuration folder;
   unsupported setup cases and single-file installations use YAML.
2. **Arrange your workspace:** open Settings → Home & environments. Choose Home,
   select an existing environment, or create one. Assign existing targets,
   dashboards and fleet tools, then arrange navigation labels and groups.
3. **Review the draft:** validation covers the full proposed merge. Inspect the
   generated YAML, document diff and effective merged diff. Existing environments
   use their owning logical document; new ones need a document destination.
4. **Save:** a revision/digest-checked save stores a pending database revision and
   history. It does not change the active configuration or filesystem sources.
5. **Activate:** apply the saved revision. With `WRITE_BACK=1`, conflict-checked file
   publication completes first. On restart the active database revision is loaded;
   pending saved changes remain pending. `FORCE_LOAD=1` instead imports source
   files on every startup. Both flags default off.
6. **Recover:** restore history into a draft, review, save and activate. For an
   interrupted write-back, reconcile conflicts or permissions and retry activation
   or restart. See [the storage contract](../docs/STORAGE.md#active-system-configuration).

![The environment form assigns targets, dashboards and fleet tools.](../assets/screenshots/environment-editor.jpg)

![Review exposes generated YAML and the precise source-file change.](../assets/screenshots/environment-editor-review.jpg)

The form does not create new dashboard layouts, view schemas or operation
bindings. Define those through the appropriate YAML/deployment workflow, then
select them in the environment editor. Existing environment IDs cannot be renamed
there, and deleting definitions remains a YAML operation. Split-file environment
definitions must be consolidated first. Form saves normalize YAML formatting and
remove comments in the affected file; the review exposes that change.

The database owns the active revision for all source providers. Git and Swarm
sources retain explicit publication workflows; publishing does not implicitly
activate their contents locally. Imports are reviewed before activation. Auth
changes require a restart/import. [Storage settings](../docs/STORAGE.md#active-system-configuration)
explain defaults, flags, exports and write-back recovery.

## Where to go next

- [Configuration editing walkthrough](../guides/configuration-workflow.md)
- [Home, page placement and navigation reference](../docs/CUSTOM_PAGES.md#global-and-environment-placement)
- [Copyable configuration snippets](../guides/snippets.md)
- [System configuration reference](../docs/CONFIGURATION.md)
- [Runnable API tutorial](../tutorials/api-interface.md)

## Browsing an environment

Select an environment to keep its targets and shared workflows together. Each
member target has a collapsible sidebar group populated from its enabled view
definitions. Opening a resource, detail, terminal or deployment workflow keeps the
same environment selected. Breadcrumbs show environment, target and view.
Changing environments is explicit through the selector or Home.

The environment overview collects each target’s configured summary cards and
existing summary panels together. Panels show up to five rows, with **View all**
opening the target’s full resource page inside the same environment. Requests are
bounded and failures remain isolated by target/view. Manual operations such as
host metrics are not automatically triggered. No cross-target mutation is implied
by displaying resources together.

Environment `batches` expose shared operations such as SSH fleet metrics or fleet
commands. Their eligible targets are intersected with the environment membership;
the execution page lets the operator choose a subset and reports each target’s
result separately. These workflows remain alongside individual target views.
`navigation` continues to control labels, grouping and ordering; target membership
determines the collapsible resource groups. Installation settings remain at Home.

Scoped resource URLs use
`#/environments/<environment>/targets/<target>/<view>` and retain this prefix for
details and workflows. Direct `#/<target>/<page>` links work without
implicitly selecting an environment. An explicit scoped URL cannot open a target
outside that environment. Environment membership controls presentation, not user
permissions. Accounts can have multiple configured roles; operation permissions
are enforced by the backend and reflected in the available UI controls. See the
[authorization reference](../docs/AUTHORIZATION.md).

### Refreshing the current page

Use **Refresh** in the top bar to refresh the current environment, dashboard or
resource page. It updates the configured automatic summaries/sources together;
target cards and individual panels do not have separate refresh buttons. A compact
collection status sits to the left of Refresh; separate source loading cards and
per-target loading badges are omitted. If collection fails, hover, focus or tap
the info icon to see the affected targets, sources and errors. These are data
collection outcomes, not workload-health checks. File
browsing uses the same top-level control to reload the current directory.
Automatic refresh intervals, where configured, remain available.

Manual resource collection and on-demand dashboard sources keep an explicit
**Collect** action. A page refresh does not start those jobs. Creation forms and
interactive terminals do not show a refresh button.

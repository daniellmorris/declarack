# Custom pages across targets

A custom page can query several configured targets and combine their responses in
one layout. It uses the same named operations, JSONata mappings, shared cards,
tables, badges, and detail routes as normal features. No resource-specific JSX or
new adapter is needed for sources using existing execution mechanisms.

A **feature** describes a capability on one target. An **environment summary**
shows feature cards grouped by target. A **custom page** composes named sources
from multiple targets and can calculate values across them.

See the full [operations dashboard preset](../configurations/operations-dashboard.yaml)
for a Docker + Swarm + Prometheus example. The normal
[example config](../dashboard.example.yaml) also includes a local Engine dashboard.

## Page definition

Add a `pages` mapping at the top level of the main system config, alongside
`targets`, `operations`, and `features`:

```yaml
pages:
  workloads:
    title: Workload overview
    description: Local containers and production services together.
    sources:
      containers:
        label: Local Docker
        target: lab
        operation: containers.list
      services:
        label: Production services
        target: production
        operation: swarm.services.list
    cards:
      - label: Total workloads
        sources: [containers, services]
        value: '$count(data.containers) + $count(data.services)'
      - label: Running local containers
        sources: [containers]
        value: '$count(data.containers[State = "running"])'
        target: lab
        feature: containers
    panels:
      - title: Production services
        sources: [services]
        rows: data.services
        target: production
        feature: services
        row_id: ID
        limit: 8
        columns:
          - {label: Service, value: Spec.Name}
          - {label: Running, value: ServiceStatus.RunningTasks}
          - {label: Desired, value: ServiceStatus.DesiredTasks}
      - title: Local containers
        sources: [containers]
        rows: data.containers
        target: lab
        feature: containers
        row_id: Id
        columns:
          - {label: Name, value: '$join(Names, ", ")'}
          - {label: State, value: State}
```

This fragment assumes existing `lab` and `production` targets enable the
`containers` and `services` features respectively. Different target IDs and
custom HTTP operations work in exactly the same way. Pages appear under the
**Custom pages** sidebar group and have routes such as `#/~pages/workloads`.
Settings is a global/system page and does not appear in environment navigation.

## Sources and capability boundaries

Each source declares `target`, `operation`, optional fixed `inputs`, optional
`label`, and optional `manual: true`. Target IDs and operation IDs must already
exist. Source inputs are checked against that target's binding schema at config
validation and again by the operation API when executed.

A page does not grant new operation permissions. Sources must be operations used
by enabled features' inventory, details, selectors, or related-resource views.
Operations exposed **only as action buttons** cannot be used as page sources.
New execution definitions still belong to the deployment-managed `operations` and
`features` config, not to the page layout.

These are trusted read conventions, not proof that every custom inventory request
is side-effect-free. Define custom inventory/detail operations as reads. There is
no ad-hoc request URL or command field in a page source.

Operations marked `on_demand`, and manual feature inventory operations, are always
manual on custom pages even if `manual: false` is supplied. For example:

```yaml
# Add this source only to a page whose production target enables host_metrics.
sources:
  metrics:
    target: production
    operation: host.metrics
    inputs: {node_id: all}
    manual: true
```

Manual sources show a **Collect** control. Opening the page does not start those
operations. They may create Swarm jobs only after explicit collection. Queries are
independent: a source's inputs are fixed config, not dynamically derived from
another source's result.

## JSONata context and dependencies

Card expressions and panel `rows` expressions receive this page context:

```json
{
  "data": {
    "containers": [{"Id": "example", "State": "running"}],
    "services": []
  },
  "sources": {
    "containers": {
      "state": "ready",
      "result": [{"Id": "example", "State": "running"}],
      "checked": "2026-11-20T12:00:00.000Z"
    },
    "services": {"state": "ready", "result": [], "checked": "2026-11-20T12:00:00.000Z"}
  }
}
```

`data.NAME` contains only the result of a successful current source. Source states
are `idle` (manual/uncollected), `loading`, `ready`, and `error`. Errors include
`error` text and a check timestamp. These timestamps are client receipt times,
not necessarily the upstream's measurement time.

Every card/panel can declare a `sources` dependency list. If omitted, it depends
on **all** page sources. The item is evaluated only when all its dependencies are
ready. A failed dependency shows unavailable; a manual/uncollected dependency
prompts collection. Unknown results are not turned into a misleading zero. A
successful empty result can correctly produce zero.

Declare dependencies explicitly so a failed monitoring endpoint does not hide an
unrelated Docker table. The dependencies gate evaluation; they do not restrict the
JSONata context. List all sources that an expression actually uses.

JSONata can join/append data as well as count it. For example, a panel can combine
resource names and identify where each came from:

```yaml
panels:
  - title: Workloads from both environments
    sources: [containers, services]
    rows: >-
      $append(
        data.containers.{"name": $join(Names, ", "), "environment": "Lab"},
        data.services.{"name": Spec.Name, "environment": "Production"}
      )
    wide: true
    columns:
      - {label: Name, value: name}
      - {label: Environment, value: environment}
```

Columns evaluate against each selected row, not the whole page context. Normalize
fields in the `rows` expression before presenting records from dissimilar APIs.

## Cards and tables

Cards accept `label`, JSONata `value`, optional JSONata `caption`/`tone`, `sources`,
and optional static `target`/`feature` navigation. A tone of `destructive` highlights
an unhealthy count. A link requires a feature enabled on that destination target.

Panels accept `title`, JSONata `rows`, `columns`, `sources`, `limit` (1–100, default
8), and `wide: true` for full width. Columns support JSONata `value`, optional
`sort_value`/`tone`, `badges`, and `truncate`. Header clicks sort all mapped rows
before the display limit. These are compact dashboard panels, not upstream paging.
Open the underlying feature for full search, paging, actions, and detail workflows.

A panel can set `target`, `feature`, and `row_id` together to link the first column
to resource details. The destination is static per panel: a table that merges rows
from different targets should omit that link or use separate linked panels.
`row_id` is a direct row key. Cards and panels do not directly execute write actions.

Limits are 16 pages per config, 24 sources per page, and 24 cards/24 panels per page.
There is no arbitrary grid designer, chart library, or persisted dashboard history.

## Refreshing, editing, and storage

Automatic sources load on page entry and global Refresh; individual source controls
refresh only that source. Requests have bounded concurrency (four per page) and a
15-second client timeout. There is no background polling. Leaving a page cancels
browser work and prevents stale updates, but cannot guarantee remote cancellation.
A global refresh preserves already-collected manual snapshots on the same unchanged
page definition; it does not resample them. Their receipt timestamp stays visible.

Page layout edits are accepted by the Settings storage workflow because they reuse
existing target capabilities. File/GitHub/Swarm stores retain their normal write
permissions and revision/deployment behavior. Changing execution definitions,
authentication, or legacy-workspace settings remains deployment-managed. Removing
a target requires updating any pages referencing it in the same config change.

Definitions live in system YAML; response snapshots live in browser memory. No
new database is needed for this feature. Persistent health history or a scheduler
is a separate capability described in [HEALTH_CHECKS.md](HEALTH_CHECKS.md).

## Global and environment placement

Custom pages can be top-level only, limited to selected environments, or both.
Page placement uses the page's `top_level` flag and each environment's existing
`pages` list. There is one page definition, even when several environments link it.

```yaml
pages:
  production-summary:
    title: Production summary
    top_level: false
    sources:
      containers: {target: production_docker, operation: containers.list}
    cards:
      - {label: Containers, value: '$count(data.containers)'}

environments:
  production:
    label: Production
    targets: [production_docker]
    pages: [production-summary]
```

This fragment assumes `production_docker` is already configured with its container
feature. As with other system fragments, mapping keys merge and lists replace.

| Placement | Configuration |
| --- | --- |
| Top-level only | `top_level: true` (the default), with no environment references |
| Specific environments only | `top_level: false`, plus their `environments.<id>.pages` lists |
| Both | `top_level: true`, plus environment page references |

An environment-only page must be assigned to at least one environment. Unknown
page references and non-boolean `top_level` values fail validation. Existing pages
stay top-level by default, including pages previously linked by environments.

Environment links use `#/environments/<environment-id>/pages/<page-id>`. The
selected environment, breadcrumb and environment-page navigation stay visible.
Global links use the existing `#/~pages/<page-id>` route. A page does not render
from an unassigned environment or from the global route when `top_level: false`.
Changing placement can therefore make an old global bookmark unavailable.

Placement controls navigation and page rendering; it is not user authorization or
a data-access boundary. Source target IDs remain explicit, and a scoped page can
intentionally query a shared or cross-environment target. No automatic environment
filtering or target substitution is applied to its queries. Existing operation
permissions still apply. Environment grouping does not create per-user RBAC.

The real lab's `optional/environment-pages.yaml` adds a page visible only in the
Local Docker environment. Copy it into `runtime/config/85-page-placement.yaml`,
save, then Reload configuration.

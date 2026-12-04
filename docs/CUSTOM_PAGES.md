# Custom pages across targets

A custom page can query several configured targets and combine their responses in
one layout. It uses the same named operations, JSONata mappings, shared cards,
tables, badges, and detail routes as normal views. No resource-specific JSX or
new adapter is needed for sources using existing execution mechanisms.

A **view** describes a capability on one target. An **environment summary**
shows view cards grouped by target. A **custom page** composes named sources
from multiple targets and can calculate values across them.

See the full [operations dashboard preset](../configurations/operations-dashboard.yaml)
for a Docker + Swarm + Prometheus example. The normal
[example config](../dashboard.example.yaml) also includes a local Engine dashboard.

## Page definition

Add a `pages` mapping at the top level of the main system config, alongside
`targets`, `operations`, and `views`:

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
    blocks:
    - id: metric-1
      type: metric
      sources:
      - containers
      - services
      value: $count(data.containers) + $count(data.services)
      title: Total workloads
      layout:
        span: 3
    - id: metric-2
      type: metric
      sources:
      - containers
      value: $count(data.containers[State = "running"])
      target: lab
      view: containers
      title: Running local containers
      layout:
        span: 3
    - id: table-1
      type: table
      title: Production services
      sources:
      - services
      rows: data.services
      target: production
      view: services
      row_id: ID
      limit: 8
      columns:
      - label: Service
        value: Spec.Name
      - label: Running
        value: ServiceStatus.RunningTasks
      - label: Desired
        value: ServiceStatus.DesiredTasks
      layout:
        span: 6
    - id: table-2
      type: table
      title: Local containers
      sources:
      - containers
      rows: data.containers
      target: lab
      view: containers
      row_id: Id
      columns:
      - label: Name
        value: $join(Names, ", ")
      - label: State
        value: State
      layout:
        span: 6
```

This fragment assumes existing `lab` and `production` targets enable the
`containers` and `services` views respectively. Different target IDs and
custom HTTP operations work in exactly the same way. Pages appear under the
**Custom pages** sidebar group and have routes such as `#/~pages/workloads`.
Settings is a global/system page and does not appear in environment navigation.

## Sources and capability boundaries

Each source declares `target`, `operation`, optional fixed `inputs`, optional
`label`, and optional `manual: true`. Target IDs and operation IDs must already
exist. Source inputs are checked against that target's binding schema at config
validation and again by the operation API when executed.

A page does not grant new operation permissions. Sources must be operations used
by enabled pages' inventory, details, selectors, or related-resource views.
Operations exposed **only as action buttons** cannot be used as page sources.
New execution definitions still belong to the deployment-managed `operations` and
`views` config, not to the page layout.

These are trusted read conventions, not proof that every custom inventory request
is side-effect-free. Define custom inventory/detail operations as reads. There is
no ad-hoc request URL or command field in a page source.

Operations marked `on_demand`, and manual view inventory operations, are always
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
blocks:
- id: table-1
  type: table
  title: Workloads from both environments
  sources:
  - containers
  - services
  rows: "$append(\n  data.containers.{\"name\": $join(Names, \", \"), \"environment\"\
    : \"Lab\"},\n  data.services.{\"name\": Spec.Name, \"environment\": \"Production\"\
    }\n)"
  columns:
  - label: Name
    value: name
  - label: Environment
    value: environment
  layout:
    span: 12
```

Columns evaluate against each selected row, not the whole page context. Normalize
fields in the `rows` expression before presenting records from dissimilar APIs.

## Cards and tables

Custom pages use one ordered `blocks` list. Each block requires a unique stable
`id`, `type` (`metric`, `chart`, `table`, or `group`). Titles are required except on groups. The old page
`cards`, `charts`, `panels` and `wide` settings are rejected, not translated.
View-level environment summary cards and resource detail panels are separate
contracts and remain unchanged.

Metric blocks accept JSONata `value`, optional `caption`/`tone`, `sources`, and
optional static `target`/`view` navigation. Semantic `tone` values can tint metrics; see [presentation](#value-formats-and-semantic-colors). Linked destinations must enable the named view.

Reusable `type: view` and standalone `type: form` blocks can be mixed with the following data blocks; see [composition](PAGES_AND_VIEWS.md).

Table blocks accept JSONata `rows`, `columns`, `sources`, `filters`, `limit`
(1–100, default 8), and optional `target`/`view`/`row_id` together for detail links.
Search, sorting, exports and paging apply to the returned dataset; this is not
upstream pagination. Normalize dissimilar API responses in `rows` first. A mixed
target table should omit the static destination or use separate linked blocks.
Metrics and plain table blocks display data. Use a reusable view block for row/detail actions, or a standalone form block for page actions; see [pages and views](PAGES_AND_VIEWS.md).

## Layout

The page `layout` accepts `columns` (1–12, default 12) and `gap`
(`compact`, `normal`, `spacious`, default `normal`). Gaps are 8, 16 and 24 pixels.
Each leaf block's `layout` accepts `span` (1 through the page column count, default
full width) and optional `min_height` (40–2000 pixels). Heights are minimums, not
clipping bounds: content and expanded data tables can grow. Chart plots reserve
extra vertical space when a taller minimum is requested.

At viewport widths below 1024 pixels every block occupies one full-width row.
At 1024 pixels and above blocks flow left-to-right, then downward, in list order.
The grid does not densely repack gaps or reorder blocks. A block that does not
fit the remaining row starts the next row. Blocks sharing a row stretch to its
height. There are no coordinates, row spans, drag-and-drop or per-block
breakpoints. Use groups for nested layouts. Use the configuration order to interleave metrics, charts and tables.

```yaml
layout: {columns: 12, gap: normal}
blocks:
  - id: total
    type: metric
    title: Total workloads
    value: $count(data.containers)
    layout: {span: 3}
  - id: trend
    type: chart
    title: CPU
    chart: area
    rows: data.history.samples
    x: time
    series: [{label: CPU, value: cpu}]
    layout: {span: 9, min_height: 320}
```

This fragment assumes the named sources already exist. Limits are 16 pages,
24 sources per page and 64 blocks per page. IDs are unique within a page and
preserve renderer state when blocks are reordered. Sources/operations remain the
same trusted execution boundary. There is no persisted dashboard history.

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
new database is needed for this view. Persistent health history or a scheduler
is a separate capability described in [HEALTH_CHECKS.md](HEALTH_CHECKS.md).

## Global and environment placement

Custom pages can be top-level only, limited to selected environments, or both.
The reserved `root` environment is Home. Place pages through environment `pages`
lists; the old `top_level` property is no longer accepted.

```yaml
environments:
  root:
    label: Home
    pages: [overview]
    navigation:
      - {item: environments}
      - {page: overview, group: Dashboards}
      - {item: checks, label: Monitoring, group: Administration}
      - {item: operations}
      - {item: targets}
      - {item: settings}
  production:
    targets: [production_docker]
    pages: [production-summary]
    batches: [fleet-command]
```

This fragment assumes the referenced targets, pages and batch definitions exist.
Root always exists, has no targets by default, and defaults to all defined pages
when its `pages` list is omitted. Set `pages: []` to remove those root placements.
Other environments default to empty page and batch lists. Root also defaults to
an empty batch list; assign both targets and batches to run fleet tools from Home.

Navigation defaults to placed pages/batches, plus installation tools in root.
An explicit `navigation` list replaces those defaults and controls order, optional
`label`, and optional `group` headings. Each entry names exactly one `item`, `page`
or `batch`. Page and batch entries must belong to that environment. Root supports
built-in items `environments`, `targets`, `checks`, `operations`, and `settings`;
these tools remain installation-wide and cannot be placed in other environments.
An empty navigation list hides all configurable links; Home and the environment
selector remain available. Navigation visibility is not authorization.

Pages may be shared by several environments. Links use
`#/environments/<environment-id>/pages/<page-id>` (including `root`). An unassigned
page does not render in that environment. The bare application URL opens Home.
The old global page route resolves against root membership.

Fleet tools use `environments.<id>.batches` and the environment's `targets`.
Omit `batches.<id>.targets` to infer eligible targets from environments assigning
that batch. Every inferred target must expose the operation with matching inputs.
An explicit batch target list may further restrict eligible targets; the UI uses
its intersection with the selected environment. Definitions are reusable across
environments, while execution retains target selection and confirmation rules.

![Configurable Home navigation](site/assets/screenshots/root-environment.jpg)

![On-demand host metrics for a synthetic SSH target](site/assets/screenshots/environment-fleet.jpg)

## Database-managed documents

The environment editor now edits database-backed logical YAML documents. Save
creates a pending revision; **Activate configuration** applies it. Source-file
ownership and split-document checks operate on those logical documents, even if
the original filesystem source is unavailable. Files are changed only when
write-back is enabled. See [storage behavior](STORAGE.md#active-system-configuration).

## Editing Home and environments in the GUI

Open **Settings → Home & environments**. Select Home or an existing environment,
or choose **Create environment** and supply a unique ID and display name.

1. Select existing targets, dashboards and fleet tools. Selecting a dashboard or
   fleet tool also adds its navigation link. Targets retain their own views.
2. Arrange navigation with the up/down controls. Set optional labels and group
   headings, remove links, or add previously hidden links. Installation-wide tools
   are available only when editing root. Hiding a link does not restrict access.
3. Choose a source file for a new or implicit definition. Existing definitions use
   their owning file automatically. Definitions split across files are blocked;
   consolidate them through the YAML editor first.
4. Select **Validate & review changes**. Inspect generated YAML, the source diff,
   and the effective merged diff. Full configuration validation includes target,
   page, batch and navigation references.
5. **Save configuration**, then **Activate configuration** to apply local changes. Saving
   records the same revision history as the YAML editor. Activation checks the exact
   saved revision; an intervening external edit must be read and reviewed again.

The form edits YAML, not a separate database model. It normalizes formatting and
removes comments in the affected file; the review shows this before saving.
Other sections are retained. When editing implicit environments for the first
time, generated groups are materialized so adding an explicit `environments`
section does not silently remove existing groups. IDs of existing groups are
fixed; creating groups is supported, while renaming IDs and deleting definitions
remain YAML operations.

Read-only configurations allow inspection and review but cannot save. Git and
Swarm-config sources reuse their existing publication workflow instead of local
save/reload. Review warnings and publication links remain visible. Local history
and restoration are available through **YAML settings & history**.

![Home and environment form editor](site/assets/screenshots/environment-editor.jpg)

![Generated YAML and source review for a training environment](site/assets/screenshots/environment-editor-review.jpg)


## Charts

Use `type: chart` blocks in the page `blocks` list. Charts reuse named
read sources, dependency status, manual collection, refresh and authorization.
No chart queries bypass adapters, and no historical samples are stored by this
renderer. Use a history-capable upstream API for trends.

| `chart` | Presentation | Series |
| --- | --- | --- |
| `line` | Lines with points and gaps for unknown values | 1–8 |
| `area` | Lines with translucent fills to zero; series overlap | 1–8 |
| `bar` | Grouped bars, including negative values | 1–8 |
| `stacked_bar` | Positive and negative values stacked separately | 1–8 |
| `donut` | Non-negative distribution, one slice per row | Exactly 1 |
| `gauge` | Semicircular range indicator using the latest row | Exactly 1 |
| `progress` | Horizontal range indicator using the latest row | Exactly 1 |
| `sparkline` | Compact line without axes or legend | Exactly 1 |

Every chart block needs `id`, `title`, `type: chart`, a `chart` variant, JSONata `rows`, JSONata `x`, and `series` entries
with `label` and JSONata `value`. `rows` evaluates against page context (`data` and
`status`); `x` and series values evaluate against each resulting row. `sources`
selects dependencies, defaulting to all page sources. Use the shared block `layout.span` for width and `layout.min_height` for minimum height. Optional `unit` (up to 32 characters) labels data values and
tooltips; expressions remain responsible for conversion (for example bytes to MB).

The page limit is 64 blocks, with eight series and 200 rows per chart.
`limit` defaults to 100 and keeps the **last** rows. The renderer preserves row
order and uses equally spaced categories, including when their labels are times.
Sort and normalize rows in JSONata; irregular timestamp intervals are not drawn
on a proportional time axis. There is no zoom, brush selection or drilldown.
Hover points/bars/slices for values; **View chart data** exposes labels and values
in a table for keyboard, mobile and precise inspection.

Gauge/progress accept numeric `min`/`max`, defaulting to 0/100; max must exceed min.
Their latest row is authoritative: a missing latest value does not reuse an older
reading. Out-of-range values remain visible as numbers with an explicit notice;
only the visual is clamped. Other chart types reject these bounds.

Only finite numeric results are plotted. Strings are not automatically coerced;
use `$number(...)` when mapping numeric strings from an API. Missing values stay
unknown, not zero. Lines and areas break at gaps. Partial stacks/distributions
show an unavailable-values notice; their totals use available samples only.
Donuts reject negative values; a zero total displays an explicit empty state.
Unhealthy/unavailable sources suppress the chart instead of implying zero usage.
Area charts are overlapping, not stacked. Pie and stacked-area types are not
implemented.

### Inventory example

The shared **Inventory charts** example in Settings → Example snippets supplies
a donut and percentage gauge from Docker container inventory. Load its documented
`10-local-docker` prerequisite first. It adds `example_charts` to Home; preserve
other IDs when replacing `environments.root.pages`.

### Trend example

This page fragment assumes an existing source named `history` returns
`{"samples":[{"time":"12:00","cpu":42},{"time":"12:01","cpu":null}]}`.
Configure that source using a verified upstream read operation before adding it:

```yaml
blocks:
- id: chart-1
  type: chart
  title: CPU trend
  sources:
  - history
  rows: data.history.samples
  x: time
  unit: '%'
  series:
  - label: CPU
    value: cpu
  limit: 120
  chart: area
  layout:
    span: 12
- id: chart-2
  type: chart
  title: CPU now
  sources:
  - history
  rows: data.history.samples
  x: time
  series:
  - label: CPU
    value: cpu
  min: 0
  max: 100
  unit: '%'
  chart: gauge
  layout:
    span: 6
```

Use `line` or `sparkline` with the same mapping for alternate trend presentations,
or `progress` for a horizontal latest-value indicator. For a stacked comparison,
use `stacked_bar` and add explicit series such as running/stopped counts to each
row. Chart types are generic across Docker, SSH, HTTP and custom adapter sources.

## Moving from the previous page schema

This is a breaking configuration change. Replace page-level `cards`, `charts` and
`panels` with `blocks`, assigning a unique ID and a type to every item. Metrics use
`title` instead of `label`; charts use `type: chart` with a separate `chart` variant.
Replace `wide` with `layout.span` and choose the desired interleaving explicitly.
The maintained presets, snippets, tutorial and demo use the new format.

Update both database active/saved documents and any external import files when
upgrading an existing installation; files do not overwrite database configuration
automatically. Back up the database and source files first. Historical revisions
retain their original schema: convert an old restored draft before reviewing and
saving it. There is no runtime translation of the old schema. View-level
summary cards and resource panels are unaffected.


## Groups: smaller blocks beside a taller block

A `type: group` block contains a non-empty `blocks` list and optionally a `title`.
It is a layout container without an extra card border and performs no queries of
its own. Place a group beside a chart to stack smaller blocks vertically:

```yaml
blocks:
  - id: summary
    type: group
    layout: {span: 3, columns: 1, gap: compact}
    blocks:
      - id: running
        type: metric
        title: Running
        value: '$count(data.containers[State="running"])'
      - id: stopped
        type: metric
        title: Other
        value: '$count(data.containers[State!="running"])'
  - id: distribution
    type: chart
    chart: donut
    title: States
    rows: data.states
    x: name
    series: [{label: Containers, value: count}]
    layout: {span: 9, min_height: 360}
```

This fragment assumes configured sources supply `data.containers` and
`data.states`. For a complete composable example, use **Stacked metrics beside a
chart** in Settings → Example snippets, with its documented local-Docker prerequisite.

* Group `layout.span` is measured in the **parent** grid, as for any other block.
* Group `layout.columns` sets the **inner** grid (1–12, default 1).
* Group `layout.gap` sets spacing between children, default `normal`. It does not
  inherit the parent's gap. `layout.min_height` is the whole group's minimum.
* Child spans are measured in the inner grid; omitted spans fill that grid.
  Groups can contain metrics, charts, tables or further groups.
* The group stretches to its outer row height. Its inner rows share available
  height; children in each inner row stretch together. Two single-column metrics
  can therefore split the height beside one tall chart. Content can still grow;
  no clipping or fixed row-height allocation is imposed.
* Below 1024px every grid, including inner grids, stacks to one column in
  configuration order. Each block then sizes naturally with its own minimum.
* A group's optional `sources` narrows its allowed source names. Children inherit
  this list by default and may select a subset; referencing outside that scope is
  rejected. Omitted group sources inherit the enclosing scope. Actual requests
  remain page-level sources, shared across blocks rather than duplicated.
* Block IDs remain unique across the **entire page**, including groups and all
  descendants. The 64-block limit includes groups. Nesting is limited to four
  block levels, counting a top-level block as level one.

Groups do not grant permissions or create a new JSONata context: every expression
still sees the existing page context. Source dependency gating applies to each
leaf block, so a failed source does not hide unrelated children. Group source
scope is dependency configuration, not a security boundary; backend operation
permissions remain authoritative.

## Value formats and semantic colors

Metric blocks and table columns accept `format`, either a name or a mapping with
`type` and optional integer `precision` (0–6, default 1). The same column formats
work in inventory, related and summary tables; formatted resource detail fields
also retain their structured/raw view when no format is specified.

| Format | Numeric input | Example display |
| --- | --- | --- |
| `number` | Number | `1,234.6` (locale dependent) |
| `compact` | Count | `1.25M` with precision 2 |
| `bytes` | Bytes | `98.7 GiB` (binary 1024-based units) |
| `duration` | Seconds | `3d 4h` (up to two non-zero components) |
| `latency` | Milliseconds | `215 ms` or `1.5 s` |
| `percent` | Percentage on a 0–100 scale | `73.2%` |

Formatting is presentation only. JSONata `value` still returns the raw numeric
value; sorting, filtering, CSV and JSON exports retain unrounded values. Hover a
formatted number for its exact value and input unit; accessible labels also expose
it. Strings are not automatically converted to numbers. Missing values render an
em dash; non-finite numbers are unavailable, never zero. For a fractional ratio,
use `value: ratio * 100` with `format: percent`. For a duration supplied in
milliseconds, divide by 1000 before applying `duration`. Latency takes milliseconds
without that conversion. Do not pre-round or stringify numeric mappings if exact
sorting/export values matter.

Metrics accept `tone` as a static semantic name or a JSONata expression returning
one. Palette: `success` (green), `warning` (amber), `destructive` (red), `info`
(blue), `muted` (neutral gray), and `default` (no tint). Existing `active` maps to
`success`. Metrics tint the background, border and value; badges share the same
palette. Color supplements text and does not replace an explicit status label.
Unknown dynamic tone results fall back to no tint; arbitrary CSS classes or colors
are not accepted as presentation styles.

Tables accept `row_tone`, using the same names or a JSONata expression evaluated
against each mapped row. Tints are subtle; hover, keyboard focus and bulk selection
remain distinguishable. Cell `tone` expressions and `badges` explain why a row is
highlighted. Related/child tables and inventory tables share these rules. Expanded
output rows stay neutral. A row tone does not change data, permissions or actions.

```yaml
blocks:
  - id: usage
    type: metric
    title: Memory used
    value: data.telemetry.memory_bytes
    format: bytes
    tone: info
  - id: readings
    type: table
    title: Readings
    rows: data.telemetry.readings
    row_tone: 'severity = "critical" ? "destructive" : severity = "warning" ? "warning" : "default"'
    columns:
      - {label: Name, value: name}
      - label: Size
        value: size_bytes
        format: {type: bytes, precision: 2}
      - label: Load
        value: load_percent
        format: percent
      - label: Status
        value: severity
        badges: {critical: destructive, warning: warning, healthy: success}
```

This fragment assumes a configured `telemetry` read source. Tone expressions on
metrics evaluate against the page context; row/cell tone expressions evaluate
against the mapped row. Treat no recent observations as unknown, not healthy or
zero, when defining domain-specific status expressions.

## Expandable dashboard table rows

A table block can use `children` to render a nested table from **already fetched
page data**. No additional request, operation or credential is introduced by
expansion. A stable, unique parent `row_id` is required; missing or duplicate IDs
leave the expander disabled. Sorting keeps open rows attached to their identities.
Expansion is session UI state and resets when the row unmounts (for example when
leaving the page, filtering it out, or moving to another page of results).

```yaml
blocks:
  - id: owners
    type: table
    title: Owners
    rows: data.inventory.owners
    row_id: id
    columns:
      - {label: Owner, value: name}
    children:
      title: Owned items
      identity: name
      expand_label: Show items
      rows: '($owner := parent.id; data.inventory.items[owner_id=$owner])'
      row_id: id
      limit: 10
      row_tone: 'status = "failed" ? "destructive" : "default"'
      columns:
        - {label: Name, value: name}
        - {label: Size, value: size_bytes, format: bytes}
        - {label: State, value: status, badges: {failed: destructive, ready: success}}
```

This fragment assumes an existing `inventory` source returns `owners` and `items`.
Child `rows` receives the normal page context (`data`, `sources`) plus `parent`,
the mapped parent row object. Bind `parent.id` to a JSONata variable before using
it inside a predicate, as above. All sources used by child expressions must be
included in the parent table's dependency list (or use its default of all sources).
Child column, sort and row-tone expressions then evaluate against each child row.
`identity` evaluates against the parent and supplies its accessible expander label;
`expand_label` defaults to “Show related resources.” The optional child `row_id`
keys child rows. Child titles are required.

The child table shares search, sorting, paging, formatting, badges and row tones
with related resource tables. `limit` sets its initial page size (1–100, default
10); the loaded dataset is not truncated. Its expansion grows the parent row to
fit content; it is not clipped by a block's minimum height. Source refreshes update
open child tables from the refreshed data. Parent export controls continue to
export parent rows; nested child rows are not added to those exports.

This first version supports one cached child-table level, with presentation fields
only: `title`, `rows`, `columns`, `row_tone`, `row_id`, `limit`, `identity`, and
`expand_label`. Operations, inputs, nested children, write actions and resource
links in child columns are rejected. API-backed resource view expansion remains
its separate existing workflow. Backend permissions on the original page sources
remain authoritative; an expansion never broadens operation access.

Set `exports: false` on a dashboard table block or resource view to hide both
CSV and JSON export buttons for that table. Omit it or set `exports: true` to
show them (the default). This is a presentation setting, not an access-control
restriction; users can still access data they are permitted to view.

### Try the current renderer in the browser playground

The [browser playground](BROWSER_DEMO.md) includes a Fleet dashboard with a
one-column metric group beside a bar chart, formatted and colored values, a
service table with `exports: false`, and cached task child rows. Its synthetic
configuration is in `frontend/src/demo/config.yaml`; inspect `pages.fleet.blocks`
in the demo Settings editor or use Reset demo to load the latest fixtures.
This example uses built-in Swarm operations and makes no real connections.

![Fleet dashboard showing nested metrics, replica chart and expanded tasks](site/assets/screenshots/browser-demo.jpg)

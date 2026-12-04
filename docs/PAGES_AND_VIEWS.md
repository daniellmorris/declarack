# Pages, reusable views and operations

Declarack has one page system. A page can contain no reusable views, one view, or
several views, alongside metrics, charts, tables and standalone forms. A view is a
reusable management interface, not a connection or a data-storage entity.

| Definition | Owns |
| --- | --- |
| Target | Connection, credentials and enabled page templates |
| Operation | Typed inputs, adapter execution and optional reusable result mapping |
| View | Inventory mapping, columns, details, forms, selectors and action bindings |
| Page | Layout, view instances, target bindings, page sources and standalone forms |
| Environment | Target grouping and page/navigation placement |
| Role | Permission to execute operations on specific targets |

![Configuration composition through pages, views, operations and adapters](site/assets/diagrams/page-composition.svg)

## Start with a standard management page

```yaml
targets:
  engine:
    connection: docker_socket
    socket: /var/run/docker.sock
    pages: [containers, images, volumes]
```

Built-in adapters ship reusable views and standard page templates. A standard page
usually contains one `type: view` block bound to `$target`. The target selects the
page ID, and composition substitutes its own ID. View definitions themselves are
shared and never mutated when instantiated against a second target.

Custom views also have an implicit, same-name standard page unless an explicit page
with that ID overrides it. This keeps a simple resource screen concise. An adapter
may instead ship operations only, views without explicit pages, or composed pages.
Its manifest registers `operations`, `views` and optional `pages` YAML files.

## Compose a page from reusable views

This example uses the built-in Docker definitions and requires the engine socket:

```yaml
targets:
  engine:
    connection: docker_socket
    socket: /var/run/docker.sock
    pages: []
pages:
  workloads:
    title: Workloads
    sources:
      inventory: {target: engine, operation: containers.list}
    blocks:
      - id: running
        type: metric
        title: Running containers
        value: $count(data.inventory[State="running"])
        layout: {span: 4}
      - id: containers
        type: view
        view: containers
        target: engine
        refresh: [inventory]
        layout: {span: 12}
environments:
  root:
    label: Home
    pages: [workloads]
```

The page enables the referenced view on its explicit target, even though that
target has no standalone pages. The view retains its selectors, details, forms,
confirmation dialogs, bulk actions, terminals and file browsing where supported
by its adapter and the current user's operation permissions.

A view block accepts `id`, `type: view`, `view`, `target`, optional `title`, static
`inputs`, `refresh`, `sources` and `layout`. Static inputs are validated against
the view inventory operation's input schema. A template uses `target: $target`;
a globally placed page must bind a concrete configured target. A mixed-target
page binds each block separately. Action targets never come from the current
sidebar selection or an untrusted row's target-shaped field.

Named page sources and a view's inventory are separate reads. This allows a view
to retain independent selectors and collection behavior. They are not a shared
cache, and using the same operation in both may perform two reads.

## Actions and targeted refresh

Successful ordinary row/detail actions reload the affected view. A view block's
`refresh` list additionally names page sources or other view block IDs to refresh.
Source names and view block IDs must be distinct. Unknown refresh names fail
configuration validation. An empty list means no additional refresh.

For example, `refresh: [inventory, other-table]` recollects the named source and
reloads the `other-table` view instance. Unrelated views keep their state. Explicit
action refresh may collect a named manual source; ordinary page refresh still
respects manual/on-demand collection rules. Source failures use the shared load
status. Inline read-output actions do not trigger write refresh behavior.

Workflow actions and bulk execution use the same operation dispatch. Standalone
form blocks refresh their declared destinations after a successful action. A
workflow can also retain its existing review/digest/version checks; page composition
does not replace them. Failed ordinary actions do not trigger the success refresh hook. Bulk completion
refreshes final inventory, including when only some selected operations succeeded.

## A page can contain a form without a view

A standalone form uses the same workflow fields, typed actions, dependent options,
confirmation dialogs and operation execution as a reusable view's workflow:

```yaml
# Add this block to the workloads page above.
- id: start-container
  type: form
  title: Start a container
  target: engine
  refresh: [inventory, containers]
  layout: {span: 8}
  workflow:
    fields:
      - key: id
        label: Container
        type: select
        required: true
        options_from:
          operation: containers.list
          rows: $
          value: Id
          label: $join(Names, ", ")
    actions:
      - label: Start container
        operation: containers.start
        bind: {id: form.id}
        validate: true
        success: Container started.
```

Use `confirmation` on an action when the operation needs review or is destructive.
The form calls only declared operations on its bound target. Interactive terminal
and file-browser transports remain view action capabilities, not standalone form
actions. Record navigation (`back`, `open`, `open_result`) belongs to view
workflows and is rejected in standalone forms. Pages may omit
`sources` when they contain only views, forms, or groups of those blocks. Metrics,
charts and plain tables still require read-source dependencies.

## Reusable data belongs in operations

An operation may declare `read_only: true` to make it usable as a page source even
when no view references it. This is a trusted configuration declaration, not an
inference from the HTTP method. Existing view inventory/detail/related reads also
remain eligible sources. Writes belong in actions, not automatically collected
sources.

Optional operation `map` is JSONata evaluated against the raw operation result,
before it is returned to any caller. It normalizes reusable data. Page `rows`,
metric `value`, chart mappings and view columns then shape that data for the UI.
Mapping is bounded and reports a structured operation error on failure.

```yaml
operations:
  articles.list:
    read_only: true
    map: '{"items": response.articles}'
    bindings:
      http:
        executor: http.request
        path: /articles
```

The hypothetical API above must return `{"response":{"articles":[...]}}`.
Target `operations` can explicitly enable declared operations for checks or other
uses without exposing a management view. Page/view references also derive operation
availability. Backend role checks remain authoritative for every execution.

## Routes and permissions

A target-bound page lives at `#/<target>/<page>`, optionally under an explicit
`#/environments/<environment>/targets/` prefix. Its view instances use
`/views/<block-id>/<record-or-workflow>` for details, creation and interactive
sessions. A globally placed page uses
`#/environments/<environment>/pages/<page>/views/<block-id>/<record>`.
Returning from a detail view returns to the containing page. Cross-view detail
links resolve sibling view instances on that page; other cross-view links require
a corresponding enabled target page. Different instances
of the same view keep their own target binding.

Read permission determines visible view definitions. Unauthorized actions are
removed from public view metadata, and every backend call is checked again.
Standalone forms require permission to their declared actions; a page containing
an unavailable form is omitted for that user. Environment membership controls
presentation, not authorization.

## Try it in the demo

Open **Management composition** in the browser demo. Start the synthetic stopped
container and watch both the running-count metric and Containers view update.
Then stop it using the view action and confirmation dialog. No Docker engine is
connected. **Fleet dashboard** remains an example of a page composed directly from
metrics, charts and a plain cached-child table.

![A page with a count, standalone form and reusable Containers view](site/assets/screenshots/page-composition.jpg)

## Breaking configuration change

`features` is removed. Define reusable UI under `views`; use `pages` on targets to
enable standard page templates. In cross-view links, use `view` rather than
`feature`. Register adapter `views` and optional `pages` files in the manifest.
Bulk action API paths use `/views/<id>/bulk/…`. Update external configuration before
activation; old saved configuration is intentionally not translated. Browser-demo
users must reset old fixtures or migrate their saved documents explicitly.

Database ownership, source imports/write-back, credentials, adapter execution and
operation permission enforcement remain separate from page composition.

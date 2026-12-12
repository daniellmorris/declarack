# Static browser playground

The browser playground runs Declarack’s existing React renderer against a
**simulated API in a service worker**. It needs static hosting only: no Python,
Docker socket, remote hosts or hosted database. Every visitor gets their own
browser-local configuration and inventories; tabs on the same origin share them.

![Static browser playground](site/assets/screenshots/browser-demo.jpg)

## Run locally

```sh
npm ci --prefix frontend
npm run demo --prefix frontend
```

Open `http://localhost:9083`. This builds the demo and starts a static preview
server. The existing Python `DECLARACK_MODE=demo` remains a separate option.

The banner labels the infrastructure as simulated and offers **Reset demo**.
Changes survive reloads in the browser’s Cache Storage, including saved and
active configuration revisions and up to 20 document snapshots. Reset restores
the supplied configuration and inventories. Clearing site data also removes them.
There is no shared server-side state or account system. Use example credentials
only; entered values are browser-local data, not a secure credential vault.

## Try the workflows

1. Open Production → Swarm A → Stacks. Expand a stack into services, then expand
   a service into its task/container rows. Pending tasks show **Not created** until
   they have a container. Services also expand directly from the Services page.
   Scale a service, then reload its overview. Swarm B has an independent inventory.
2. Open standalone Docker to start/stop/pause containers, inspect health-check JSON,
   remove resources, pull a simulated image, or collect volume sizes.
   **Compose projects** discovers sample projects from simulated resource labels.
   Expand `inventory` to see its containers and their Compose service names,
   including a stopped container. The `backups` project illustrates retained
   storage without containers. Project details also show related volumes.
   Compose source editing and lifecycle actions require the real backend.
3. Open **Fleet dashboard** to query both Swarms and standalone Docker together.
   Its nested **Fleet summary** stacks formatted, colored metric cards beside a
   grouped replica chart. Services below their desired replicas are highlighted.
   Expand a service in **Swarm A services** to search and page through its cached
   tasks, including node and container identity, without another source request.
   This dashboard table sets `exports: false`; other inventory tables retain CSV
   and JSON exports. Inspect `pages.fleet.blocks` in Settings to copy the pattern.
   Monitoring includes simulated Grafana dashboards and Prometheus scrape targets;
   the SSH host supports sample metrics and simulated command output.
4. Open **Management composition** to try a reusable Containers view next to a
   standalone Start form. Starting or stopping a synthetic container refreshes
   the running-count source; the form also refreshes the Containers view.
5. Open **Settings**, select `dashboard.yaml`, change a page title or columns,
   then **Review & save file → Save configuration → Activate configuration**.
   Saving and activation remain separate, just as in the real application.
6. Try the Credentials editor using synthetic values, or copy example snippets.
7. Reset the playground when finished.

Returning visitors retain their saved page configuration and resource samples.
Use **Reset demo** to load newly added sample pages such as Compose projects;
this removes that browser's saved demo edits. Real standalone Docker installs
already enable Compose projects by default. For explicit target configuration,
include `compose` in the target's `pages` list.

This is a curated simulation, not a Docker emulator. Unsupported actions return
an explicit demo error. Terminals, real connection tests, stack deployments,
arbitrary command/HTTP execution, scheduled check execution and source-provider
import/publication require the real backend. Configuration validation checks the
demo’s supported structure; it does not execute Python adapter validators. New
custom pages/views can reuse simulated operations, but new operation definitions
do not automatically gain an executable simulation. Configuration containing
scheduled checks does not start a scheduler in the browser.

## Publish on static hosting

```sh
npm ci --prefix frontend
npm run build:demo --prefix frontend
```

The same demo can be built at a domain root or under a subpath. For a subpath,
include its leading and trailing slashes:

```sh
npm run build:demo --prefix frontend -- --base=/declarack/demo/
```

Publish **`frontend/dist-demo/`** at that exact directory on an HTTPS static host.
Asset URLs, API requests, the worker registration/scope and Reset demo all use the
build base. The emitted worker filename contains a content hash so CDN caching
does not pin visitors to an older simulation after deployment. The worker handles only API paths inside its own directory; sibling
documentation and the rest of the website are outside its scope. State is stored
under a key derived from that scope, so different demo paths remain independent.
HTTPS is required except on localhost. If a normal app replaces a demo at the
same path, its bootstrap unregisters that path’s known worker and reloads before
making API calls.

Our public locations are:

- [Browser demo](https://daniellmorris.com/declarack/demo/)
- [Documentation](https://daniellmorris.com/declarack/docs/)
- [Project links](https://daniellmorris.com/declarack/)

The **Documentation and demo** workflow builds both outputs, validates links and
demo contracts, then publishes generated files to `public/declarack/` in
`daniellmorris/daniellmorris.github.io`. Its existing Astro Pages workflow deploys
them with the personal website. The application repository is public;
only the curated docs and compiled demo are copied into the website. The website’s other source
files and pages are preserved. Pull requests build an artifact without publishing.

Publishing uses the `DECLARACK_SITE_DEPLOY_KEY` Actions secret: an SSH deploy key
restricted to the website repository. Its GitHub permission allows repository
writes; the publisher script limits its own changes to generated Declarack paths.
Rotate it by replacing the website deploy key and the source repository secret.
Do not add real credentials or private environment snapshots to demo fixtures or
published documentation. The output is public by design.

For local verification of the complete site bundle:

```sh
npm run build:demo --prefix frontend -- --base=/declarack/demo/
DOCS_SITE_URL=https://daniellmorris.com/declarack/docs/ .venv-docs/bin/python tools/docs.py build
.venv/bin/python tools/site.py
```

The assembled `.site-build/` contains `demo/`, `docs/` and a link page. The regular
Build workflow still offers a standalone `declarack-browser-demo` artifact for
root hosting; no Python server, Functions or database binding is required.

## Maintain the simulation

- `frontend/src/demo/config.yaml`: editable default configuration; uses production
  schemas, views, operations and JSONata mappings.
- `frontend/src/demo/seed.json`: generated, checked-in adapter contracts and
  synthetic Docker fixtures. No real environment snapshots or credentials.
- `state.mjs`, `api.mjs`, `operations.mjs`: demo-only state, API contracts and
  explicit simulated operations.
- `worker.js`: intercepts same-origin `/api/` requests, serializes updates and
  persists state. Unknown API requests fail locally; there is no network fallback.
  Static asset requests continue to the static host.
- `bootstrap.js`: registers the worker before the renderer mounts and adds the
  demo banner/reset control.

After changing built-in view/operation YAML, fixtures or default demo config:

```sh
.venv/bin/python -m tools.demo_seed
npm run test:demo --prefix frontend
npm run build:demo --prefix frontend
```

The exporter validates the default configuration using the actual Python
`Dashboard` and adapter discovery without opening network connections. CI runs
`python -m tools.demo_seed --check` to detect stale generated contracts. The JSON
is checked in so static hosts need only Node to build the playground.

A normal `npm run build --prefix frontend` excludes the demo modules, worker and
YAML parser from its emitted JavaScript. The Docker image continues to serve that
normal production build. Simulation code stays outside the framework and adapters.

## Updating from earlier demo versions

The service worker updates application code, but existing browser-local saved and
active configuration is intentionally retained. Use **Reset demo** to load the
latest fixtures, including nested groups, the replica chart and task expansion.
Reset discards only this playground's local changes. Save any synthetic configuration
you want to retain first. The normal production build does not include demo fixtures.

HTTP targets accept `max_response_mib` (integer 1–64, default 2), and table/view
`exports` accepts a boolean, matching production validation for those settings.
The playground never makes upstream HTTP calls, so the byte limit is only validated
here; real response collection and enforcement require the Python backend.

## Notification template preview

Open **Settings → Notifications → Message templates** to edit a temporary title
or body and preview failure/recovery text. The demo uses the backend-exported
placeholder/default contract and a disabled synthetic check named **Demo service
(preview only)**. The example Declarack URL is illustrative. Preview is computed
inside the browser, does not contact providers and does not alter configuration
or delivery history. Notification saves, tests and scheduled delivery remain
disabled; the UI labels these boundaries. The source configuration and preview
contract are exported by `python -m tools.demo_seed` and verified in CI.

### MCP instructions

Settings → AI assistant access shows Codex/Claude plugin installation choices, direct MCP setup
and the starter prompt. This browser-only
demo cannot accept external MCP connections or issue access tokens; install Declarack
to use [authenticated MCP setup](MCP.md).

## Guided configuration forms

Checks and notification destination setup use the same exported YAML workflow
definitions as the controller. Probe inputs use exported built-in operation
schemas. Review/save/activation are simulated in browser storage; live probes,
scheduled collection and outbound notification delivery remain disabled.
Custom operation-input forms require a real backend. No real credentials should
be entered in the playground. Notification review summaries hide URL contents,
but saved synthetic documents still contain the entered values.

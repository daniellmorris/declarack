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

1. Open Production → Swarm A → Services. Scale a service, then reload its overview.
   Swarm B has an independent inventory.
2. Open standalone Docker to start/stop/pause containers, inspect health-check JSON,
   remove resources, pull a simulated image, or collect volume sizes.
3. Open **Fleet dashboard** to query both Swarms and standalone Docker together.
   Monitoring includes simulated Grafana dashboards and Prometheus scrape targets;
   the SSH host supports sample metrics and simulated command output.
4. Open **Settings**, select `dashboard.yaml`, change a page title or columns,
   then **Review & save file → Save configuration → Activate configuration**.
   Saving and activation remain separate, just as in the real application.
5. Try the Credentials editor using synthetic values, or copy example snippets.
6. Reset the playground when finished.

This is a curated simulation, not a Docker emulator. Unsupported actions return
an explicit demo error. Terminals, real connection tests, stack deployments,
arbitrary command/HTTP execution, scheduled check execution and source-provider
import/publication require the real backend. Configuration validation checks the
demo’s supported structure; it does not execute Python adapter validators. New
custom pages/features can reuse simulated operations, but new operation definitions
do not automatically gain an executable simulation. Configuration containing
scheduled checks does not start a scheduler in the browser.

## Publish on static hosting

```sh
npm ci --prefix frontend
npm run build:demo --prefix frontend
```

Publish **`frontend/dist-demo/`** at the root of a dedicated HTTPS origin. Use the
provider’s included hostname for a demo without domain-registration costs. For
Cloudflare Pages, use repository root as the working directory, the commands above,
and `frontend/dist-demo` as the output directory. No Functions or database binding
is needed. The GitHub build workflow also publishes this folder as the
`declarack-browser-demo` artifact. Hosting is a separate step; building does not
create a public deployment.

The service worker must be served as JavaScript from `/demo-worker.js`, without an
HTML fallback or aggressive immutable caching. Standard static assets may be
cached. Root hosting is intentional: the normal app calls absolute `/api/` paths.
HTTPS is required except on localhost. Do not put the playground on the same
origin as a live Declarack installation. If production replaces a demo on the
same origin, its bootstrap unregisters the known demo worker and reloads before
making API calls.

## Maintain the simulation

- `frontend/src/demo/config.yaml`: editable default configuration; uses production
  schemas, features, operations and JSONata mappings.
- `frontend/src/demo/seed.json`: generated, checked-in adapter contracts and
  synthetic Docker fixtures. No real environment snapshots or credentials.
- `state.mjs`, `api.mjs`, `operations.mjs`: demo-only state, API contracts and
  explicit simulated operations.
- `worker.js`: intercepts same-origin `/api/` requests, serializes updates and
  persists state. Unknown API requests fail locally; there is no network fallback.
  Static asset requests continue to the static host.
- `bootstrap.js`: registers the worker before the renderer mounts and adds the
  demo banner/reset control.

After changing built-in feature/operation YAML, fixtures or default demo config:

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

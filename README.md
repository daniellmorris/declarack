# Declarack

**Administration interfaces, defined in configuration.**

Declarack turns connections, operations, and YAML definitions into a working admin
interface: searchable tables, dedicated detail pages, forms, confirmed actions,
terminals, and environment summaries. Start with Docker and Swarm management, then
bring your own HTTP APIs or SSH hosts into the same workspace.

Manage a homelab, operate a small Swarm, or assemble an internal administration
portal without writing a new frontend for every integration.

[![Declarack fleet dashboard showing running and desired replicas across two Swarms, with a service expanded to show its tasks](docs/site/assets/screenshots/browser-demo.jpg)](https://daniellmorris.com/declarack/demo/)

*Fleet dashboard with sample data. Select the screenshot to open the interactive demo.*

- **One view across environments.** See configured systems together, or define
  custom pages that query multiple targets and combine their results with JSONata,
  including line/area, grouped/stacked bar, donut, gauge, progress and sparkline
  charts, filterable tables and opt-in refresh.
- **Useful Docker management from day one.** Manage Compose projects and Swarm
  stacks; inspect resources, read logs, open container terminals, and clean up storage.
  Edit or duplicate standalone containers with reviewed plans and retained backups.
- **Configuration-driven extensions.** Define API operations, map results with
  JSONata, and reuse views and workflows across environments.
- **Checks and alerts beside your workloads.** Create scheduled checks and service
  destinations through configuration-defined forms, evaluate responses with JSONata,
  and send failure/recovery messages directly through bundled Apprise.
- **AI-assisted setup.** Authenticated MCP and shared Codex/Claude plugins can draft,
  review and save server configuration, with separate activation permission.
- **A small, modular core.** Python backend, React UI, folder-discovered adapters,
  and on-demand node work. Swarm workers are reached through jobs, not SSH.

Use Declarack when you want one configurable interface for operating systems and
checking their health. Read [Declarack, Uptime Kuma and Portainer](docs/COMPARISON.md)
for strengths, tradeoffs and the distinction between built-in and custom workflows.

Configuration is database-managed: review and save a draft, then **Activate
configuration**. Files seed or explicitly update that database; source publication
is optional. [Credential profiles](docs/CREDENTIALS.md) support entered values or
mounted files. See [configuration ownership](docs/STORAGE.md#active-system-configuration).

## Documentation

For automation, see the [HTTP API reference](docs/API.md), endpoint catalog and first-call tutorial.

Read the [quickstart](docs/site/start/quickstart.md), follow the runnable
[API interface tutorial](docs/site/tutorials/api-interface.md), or browse the
[configuration reference](docs/CONFIGURATION.md). To preview the complete searchable
documentation website locally, see [documentation development](docs/site/project/documentation.md).

## Start with a configuration

Already running with editable folder-style configuration documents? Open **Targets → Add integration**
to generate and review a Docker, Swarm, SSH, Grafana, Prometheus or HTTP API configuration.
Save it as a new logical YAML fragment, then activate configuration.

| Your use case | Included starting point |
| --- | --- |
| Standalone Docker / Compose apps | [Docker management](configurations/docker.yaml) |
| Swarm services, stacks, and nodes | [Swarm management](configurations/swarm.yaml) |
| A custom page across Docker, Swarm, and monitoring | [Operations dashboard](configurations/operations-dashboard.yaml) |
| Local Docker plus a remote Swarm | [Multiple environments](configurations/remote-swarm.yaml) |
| Linux host metrics | [SSH host](configurations/ssh-host.yaml) |
| Existing target health and alerts | [Prometheus](configurations/prometheus.yaml) |
| Existing dashboard inventory | [Grafana](configurations/grafana.yaml) |
| Your own application API | [Complete custom application example](docs/examples/http-environments.yaml) |

Docker/Swarm presets include management actions. Prometheus/Grafana presets are
read-only integrations with existing services. See the [configuration catalog](configurations/README.md)
for connection requirements, API/version notes, and instructions for combining them.
The Docker image includes these presets at `/app/configurations`.

## Try the complete multi-environment lab

Run [the real Docker-in-Docker lab](examples/multi-environment/README.md): two
Swarms with one manager and one worker each, running services, Grafana, Prometheus,
and your host Docker engine, connected through direct access or SSH tunnels.

```sh
python3 examples/multi-environment/lab.py up --http-mode ssh
```

The lab GUI uses port 9080 and keeps the normal port-8080 installation separate.
See the lab guide for generated credentials, host SSH commands, transport choices,
and the complete five-target Declarack configuration.

## Run locally

From a checkout with Docker available:

```sh
export DECLARACK_PASSWORD='replace-with-a-strong-password'
docker compose up -d --build
```

Open [Declarack](http://127.0.0.1:8080) and sign in as `admin` on the login page.
The password seeds the first database administrator only; later environment changes
do not rotate that account. Manage accounts under **Settings → Users**.
The default setup detects a local Swarm manager or standalone Docker engine. To choose an explicit
configuration, follow the [catalog setup](configurations/README.md#run-a-selected-configuration).
No Docker/Swarm experience is required to configure an HTTP API integration, but
you do need a reachable API and knowledge of its response shape.

The Compose service publishes to loopback and persists saved sources/credentials
in its `declarack-data` volume. For remote access, use an SSH tunnel or a trusted
HTTPS reverse proxy, or configure native TLS. See
[administrators, password recovery and TLS](docs/USERS_AND_TLS.md) for bootstrap
files, session/CSRF clients, certificate persistence and proxy trust. All
administrators have full installation access. Docker socket access gives Declarack
administrative control of the connected engine. Keep its data volume private and back it up.

Set `DECLARACK_STACKS_DIR` to a host directory for local stack sources; Compose
mounts it read-only at `/stacks`. Use `DOCKER_SOCKET` for an alternate socket when
running Python directly, and mount/select that socket explicitly in container deployments.

## Make it your administration interface

The [system configuration](docs/CONFIGURATION.md) controls environments, enabled
capabilities, operation definitions, views, workflows, and authentication. It is
broader than a dashboard layout. Existing adapters cover Docker, Swarm jobs, SSH,
and HTTP; new execution mechanisms can be added as trusted adapter packages.

This is a configurable administration framework with Docker/Swarm as its most
complete application. Config-defined charts and persisted scheduled checks are
available, along with [configured roles and operation permissions](docs/AUTHORIZATION.md).
[Apprise notifications](docs/NOTIFICATIONS.md) deliver configured failure and recovery
alerts directly from the controller. Visual chart builders and SSO are not implemented;
see [health checks](docs/HEALTH_CHECKS.md).

Upgrading from the previous product name? Read the [rename guide](docs/RENAMING.md)
before changing your Compose service or data-volume mapping.

## Deploy stacks

1. Under **Workspace**, open **Stacks**. Create a stack or edit the source of an existing stack, and choose one source.
   - **Compose editor** stores the YAML in Declarack.
   - **Mounted folder** loads `docker-compose.yml` or `docker-compose.yaml` from a directory relative to the mounted source root. Enter `.` to use the root.
   - **Git repository (HTTPS / SSH)** supports branches, tags and commit IDs across Git providers, with target-scoped credential references. See [registry credentials and Git sources](docs/REGISTRIES_AND_GIT_SOURCES.md).
2. Choose **Save source**, then **Preview**. The preview records the exact resolved commit for Git sources. Use **Validate** to run `docker stack config`.
3. Choose **Deploy stack** for a new stack or the applicable update action for an existing stack, then confirm. Declarack checks the preview against the current Compose file and Git commit before running `docker stack deploy`. Check the stack’s service and task views while Swarm converges.

For an existing stack, choose **Update in place** to keep services absent from the reviewed file, **Update and remove orphaned services** to prune those services, or **Replace stack** to validate the Compose file, remove the deployed resources, and redeploy. Replace causes downtime and keeps volumes by default. Turn on **Clear selected volumes during replacement** to scan nodes and explicitly select volumes to delete. Only existing, stack-labeled local volumes referenced by the deployed services and declared under their default stack-scoped name in the reviewed source are eligible. External, shared-driver, and volumes attached to unrelated containers are excluded. Use the same updated image for Declarack and its node jobs. If the new deployment fails after removal, inspect the cluster and redeploy when the cause is resolved.

To tear down a deployed stack, open its **Source** page, choose **Remove deployed stack**, and confirm. Docker removes services and stack-owned networks, configs, and secrets. The saved source and volumes are retained. Preview and deploy the source to recreate the stack.

Select **Automatically deploy branch changes** to track an explicit GitHub branch. Tracked stacks deploy the latest observed commit and show the outcome in **Deployment status**. Tag and folder updates use a reviewed manual deployment. Git retrieval and extraction are bounded; see the [source limits](docs/REGISTRIES_AND_GIT_SOURCES.md). Only regular files and directories are materialized. Use stack files from trusted sources. Target-scoped registry credential files now support private image pulls, Compose up, Swarm stack deployment with worker authentication, and reviewed service edits. Bind mount paths in service definitions must exist on the target Swarm nodes.

## Manage configs and secrets

Use **Configs** or **Secrets** to create a resource from pasted text or a file of up to 500 KiB. The GUI displays references from running service definitions. To rotate a config or secret, create a new version, update your Compose source to use it, redeploy, and remove the old version after it has no service references. Reference Swarm resources as `external: true` in Compose and keep secret values out of Compose files. Docker Swarm returns metadata and usage for secrets after creation.

The dashboard also supports scaling services, node scheduling changes, and recent logs. A standalone engine or worker can display local container data and logs.

## Demo and development

For a backend-free playground, run `npm run demo --prefix frontend` after
installing frontend dependencies. This serves the existing GUI with a browser-only
simulated API. See [static browser playground](docs/BROWSER_DEMO.md) for free static
hosting, supported workflows and limitations.

Run the demo directly from the production image:

```sh
docker build -t declarack .
docker run --rm -e DECLARACK_MODE=demo -p 127.0.0.1:8080:8080 declarack
```

The demo uses sample inventory and temporary data. For local development with Node 22.12+ and Python 3.12+, run:

```sh
npm --prefix frontend ci
npm --prefix frontend run build
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
DECLARACK_MODE=demo .venv/bin/python -m backend.server
```

A local Docker CLI enables Compose validation in the demo. Networks with a private CA can pass a host CA bundle to Docker BuildKit with `--secret id=build_ca,src=/path/to/ca-bundle.crt`. This only affects dependency installation during the build.

## Released container archives

Tagged builds publish multi-platform images to GHCR and export an amd64 container
archive with `SHA256SUMS` and `image-reference.txt` as a release workflow artifact.
Release assets can distribute these same files to hosts without registry access.
Verify the checksum, then use `docker load -i declarack-linux-amd64.tar.gz` on an
amd64 host. This loads the released image; it does not start or update containers.
Keep the existing configuration mounts, credentials and persistent data volume
when updating the controller. Swarm nodes still need a reachable registry image
for their helper jobs.

## Node jobs, volumes, and host metrics

Build and publish this same image to a registry that the Swarm nodes can pull from. Set `DECLARACK_AGENT_IMAGE` to that image reference on the manager, preferably by digest. Use the same version for the dashboard and node jobs.

- In **Volumes**, choose a node or all nodes to see the volume driver and local container attachments. Use **Collect volume sizes** to include size data. Create a named local volume on a selected node or remove an unused volume. Docker enforces its own in-use checks. Removing a volume deletes its data.
- To enable host metrics, set `DECLARACK_HOST_METRICS=1` on the dashboard. Open **Host metrics**, select a node, and choose **Collect** to see CPU, memory, host disk, swap, network throughput, kernel, and uptime. Each snapshot shows its collection time. Disk capacity is measured on the filesystem containing `/etc` by default. Set `DECLARACK_HOST_DISK_PATH` to an absolute directory on a different node filesystem, such as the Docker data directory, to measure it instead.
- Volume jobs mount the selected node’s Docker socket. If all worker sockets use an alternate path, set `DECLARACK_WORKER_SOCKET` to that host path. Metrics jobs use read-only Linux host mounts.
- Jobs require a ready, active Linux node and a Docker Engine with support for replicated jobs. The manager pins each job by node ID, reads its JSON result via Docker task logs, and removes the job. A timed-out write can have an unknown outcome, so refresh the volume list before retrying. No inbound callback or persistent worker process is required.

## Networks and detail pages

**Networks** lists Swarm overlays and networks known to the connected Docker engine. Open a network to see its scope, driver, IPAM subnets, Swarm service references, and endpoints reported by that engine. Selected/all-node inventory and node-local inspection are available. Local network actions can target the owning node. Overlay mutations use the manager. See [Docker action coverage](docs/DOCKER_ACTIONS.md).

Resource details and creation forms have their own URLs. Use the back link or your browser history to return to the inventory.

## Configured targets and adapters

`DECLARACK_CONFIG` can point to one file or a folder. Folder YAML fragments merge
into one system configuration; Settings can show each file and reload validated
changes without rebuilding the application. Start with the
[folder example](configurations/folder-example/README.md) and [merge/reload guide](docs/CONFIG_FOLDERS.md).

The main YAML is Declarack's **system configuration**: it controls connections, capabilities, execution definitions, UI presentation, and authentication. Read the [complete configuration guide](docs/CONFIGURATION.md) for schemas, examples, storage modes, edit restrictions, and runtime settings. A [complete custom API example](docs/examples/http-environments.yaml) is included.

Without a config file, Declarack chooses a local Docker mode from the default socket. If the socket is unavailable, it starts with an empty workspace. To use configured targets, start with [dashboard.example.yaml](dashboard.example.yaml), mount it as `/etc/declarack/dashboard.yaml`, and set `DECLARACK_CONFIG=/etc/declarack/dashboard.yaml`. Mount the sockets and credential files referenced by that config. Use `auth: {provider: local, bootstrap_credential: login, session_hours: 8}`
with a named basic `login` profile referencing a mounted password file, or use
`DECLARACK_PASSWORD_FILE` / `DECLARACK_PASSWORD` for first-account bootstrap.
Existing `provider: basic` / `credential` configuration must migrate to
`local` / `bootstrap_credential`; HTTP Basic Auth clients must use login cookies
and CSRF/action headers. Accounts are stored separately from YAML.

The example enables standalone Docker. Add a Swarm manager, an SSH host, or an upstream HTTP API as another target. Swarm never uses SSH to reach workers. SSH host metrics require `python3` on the remote Linux host and an OpenSSH-format identity readable by the dashboard. Enable `stacks`, `configs`, and `secrets` in each applicable Swarm target. The same YAML renderer serves configured targets and single-manager installs. Each target keeps source records in its own logical database scope. SQLite is the default; PostgreSQL is optional. See [storage and migration](docs/STORAGE.md).

The app discovers built-in adapters in `/app/backend/adapters` and additional packages in `/etc/declarack/adapters` or `DECLARACK_ADAPTER_DIR`. Mount additional adapters read-only and restart to load them. An adapter can register a connection, operation executor, and optional YAML files with operations and views. See the [architecture writeup](ARCHITECTURE.md) for the boundaries and the existing `backend/adapters/` packages for the actual config schema.

### Settings storage

Settings validates changes and can test a target connection. Saving creates a
database revision. Activate the saved revision separately to apply it. Folder-style
documents support reviewed operation and view changes. Single-file editors require
a source import for those definitions. Authentication changes require a restart to
take effect, and loading new adapter packages requires restarting the controller.

Choose a configuration import source with `DECLARACK_CONFIG_STORE`:

- **File** (default) reads the file or folder selected by `DECLARACK_CONFIG`. A read-only source mount works for database-only editing. Enable `DECLARACK_CONFIG_WRITE_BACK=1` and mount the source directory writable to publish local files on activation.
- **Swarm** and **GitHub** are single-document sources. Publication to either provider is a separate action. See the [provider settings and publication steps](docs/CONFIGURATION.md#settings-editing-and-storage).

See the [storage guide](docs/STORAGE.md#active-system-configuration) for import,
activation, backups, and recovery.

Run the adapter and storage tests with `python -m unittest discover -s backend/tests` after installing the Python dependencies.

### Remote Docker over a managed SSH tunnel

For a remote manager, replace the target's `socket` setting with `ssh_tunnel`. The dashboard container starts OpenSSH as a subprocess when the connection is needed, keeps it alive, and reconnects after a failure. No host-side tunnel service or Docker TCP listener is required.

```yaml
targets:
  production:
    connection: docker_socket
    swarm: true
    ssh_tunnel:
      host: swarm-manager.example.com
      remote_socket: /var/run/docker.sock
      credential: tunnel_production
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
    - host_metrics
    agent_image: registry.example.com/declarack:0.3
    host_metrics: true
credentials:
  tunnel_production:
    type: ssh
    username: dashboard
    private_key:
      file: /run/secrets/production_ssh_key
    known_hosts:
      file: /etc/declarack/known_hosts
```

Mount the OpenSSH-format private key and a verified `known_hosts` file in the container. Set the private key mount to mode `0400` and make it readable by the dashboard process. The manager's SSH server must allow stream-local forwarding and the SSH account must be able to access the manager's Docker socket. A nonstandard SSH port can be set with `port`. The socket is private to the dashboard container. Use a separate target for each manager. Swarm reaches workers via the manager's Docker API.

Stack operations and the bundled Docker CLI use the selected manager connection too. The Swarm-backed Settings store still uses its deployment-side manager socket, configured separately with `DECLARACK_CONFIG_SOCKET`.

## Docker actions and interactive terminals

See [Docker GUI action coverage](docs/DOCKER_ACTIONS.md) for the implemented action matrix, configuration examples, terminal behavior, and remaining CLI coverage.

Standalone Docker targets also expose **Compose projects** for discovery, saved inline, mounted-folder and Git sources, and reviewed lifecycle actions. GitHub branch tracking is available for Compose as well as Swarm. On Swarm, worker-local container and task terminals use temporary node relay jobs from the configured `agent_image`. See the action coverage document for setup and constraints.

## View existing Compose files from the host

Optionally mount the host filesystem read-only and expose reported Compose files:

```sh
# Native Linux Docker host:
docker compose -f compose.yaml -f compose.host-files.yaml up -d --build

# Docker Desktop on macOS (reported paths under /Users):
docker compose -f compose.yaml -f compose.host-files.macos.yaml up -d --build
```

These optional overrides set `DECLARACK_COMPOSE_HOST_ROOT=/mnt/host`. Native Linux
mounts `/` there; the macOS override mounts `/Users` at `/mnt/host/Users` because
Docker Desktop's `/` is the Linux VM filesystem. Narrower read-only binds work too
when they preserve the reported absolute path beneath `/mnt/host`.

Open a Compose project and select **View host Compose files**. Missing, unreadable,
non-regular or oversized files are reported individually. The viewer reads files;
it does not save a deployment source or alter the project. A host-root mount grants
the dashboard read access to the selected host paths, so it is opt-in.

For multiple targets, set each target's `host_root` to the matching mounted host
filesystem. A local mount cannot expose a remote Docker host's files; SSH-tunnel
targets require an explicit per-target mapping. When running the Python development
server directly on the same host as the Compose source files, use
`DECLARACK_COMPOSE_HOST_ROOT=/` without a container bind mount.

## Multi-environment dashboard

For custom pages with cross-target queries, shared JSONata context, cards, and
tables, see the [custom pages guide](docs/CUSTOM_PAGES.md). The Environments page
below remains the navigation view for individual targets.

Home and environment navigation expose configured pages and target page groups.
Define connections under `targets`, grouping under `environments`, and reusable UI
under `views`. Pages select and bind those views; they do not discover or create
remote connections automatically. Data collection uses the shared top-level
Refresh control. See [pages and reusable views](docs/PAGES_AND_VIEWS.md).

Standalone Docker summaries show Compose projects, total/running/not-running
containers, and image counts when those views are enabled. Swarm overview
summaries show services, ready nodes, stacks, and services below desired replicas.
A failed summary is isolated to its environment; partial results remain usable.
**Loaded** means summary requests succeeded, rather than a health guarantee.
Targets without summary definitions still offer links into their workspaces,
including SSH hosts whose metrics require manual collection.

Collection runs only on page entry or explicit refresh, with at most four requests
in flight and a 15-second client timeout per request. Leaving the page cancels
pending browser requests; it does not guarantee cancellation of work already
started on a remote server. No host-metric or volume-inventory jobs are started by
this dashboard.

Adapters and custom views opt in using the existing view operation and
JSONata expressions, for example:

```yaml
views:
  asset_inventory:
    title: Assets
    operation: inventory.list
    rows: items
    columns: [{label: Name, value: name}]
    environment:
      cards:
        - {label: Assets, value: '$count(items)'}
        - label: Unhealthy
          value: '$count(items[healthy = false])'
          tone: '$count(items[healthy = false]) > 0 ? "destructive" : null'
```

Each card supports `label`, JSONata `value`, optional JSONata `caption` and `tone`,
and an optional destination `view`. Environment summaries must use operations
without inputs and cannot be marked manual or on demand. Declare summaries only
for inexpensive read operations. They inherit each target's enabled pages and
operation permissions; connection settings and credentials are not sent to the UI.

See [Targets, environments, and persisted checks](docs/ENVIRONMENTS_AND_CHECKS.md) for grouping connections and scheduled monitoring.

See [Portainer parity review](docs/PORTAINER_PARITY.md) and [volume browsing / multi-target batches](docs/VOLUME_BROWSER_AND_BATCHES.md).

Resource editing is driven by adapter YAML and [reusable workflow capabilities](docs/FRAMEWORK_WORKFLOWS.md), including typed JSON forms, change previews and version-checked Swarm updates.

See [source-based forms and tracked operation plans](docs/RESOURCE_CLONING_AND_PLANS.md)
for reusable row editors, adapter plans, recovery behavior and container recreation limits.

[Tables, bulk actions and charts](docs/TABLES_BULK_AND_CHARTS.md) explains reviewed
resource selection, CSV/JSON exports and multi-source chart configuration.

See [integration templates and dynamic form options](docs/TEMPLATES_AND_DYNAMIC_FORMS.md) for the Add integration workflow, adapter-owned presets, dependent dropdowns and validation.

Contributor setup, module boundaries and local verification commands are in the
[code organization guide](docs/CODE_ORGANIZATION.md).

Configuration folders can be edited from Settings with full-merge validation,
source and effective-config diffs, and local revision history. Save a reviewed
logical document, then activate to apply it. Historical content restores into a draft for review.
See [configuration editing and recovery](docs/CONFIG_FOLDERS.md#reviewed-edits-and-recovery).

For AI-assisted setup, load [CONFIG_SKILL.md](CONFIG_SKILL.md): a portable guide
for creating, validating and applying Declarack configuration. Contributors and
coding agents should start with [AGENTS.md](AGENTS.md).

Persistence defaults to a local SQLite database. PostgreSQL is available through
a database URL or mounted URL secret. Existing installations need an explicit
[storage import](docs/STORAGE.md); both backends currently support one active controller.

## License

Declarack is licensed under the [MIT License](LICENSE). Third-party dependencies
retain their respective licenses.

### Set up with an AI assistant

Start with `targets: {}` or, without an explicit configuration, start without a
reachable Docker socket. Declarack shows **Set up with AI**. Open **Settings →
MCP** to create an expiring access token and connect a compatible AI assistant.
It can draft, validate and save server configuration files; activation requires
a separate token permission. MCP is authenticated even with public dashboards.
Install the [shared Codex/Claude Code plugin](docs/AI_PLUGINS.md), or use the
[direct MCP client instructions](docs/MCP.md).

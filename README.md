# SwarmDeck

SwarmDeck runs on one Docker Swarm manager and talks to its Unix socket. The production image serves a Vite-built React frontend, runs a Python API, and bundles the Docker CLI for short-lived stack commands.

## Run on a Swarm manager

Use a manager where `docker info` reports that Swarm is active and the engine is a manager:

```sh
export SWARMDECK_PASSWORD
read -rsp 'SwarmDeck password: ' SWARMDECK_PASSWORD
docker compose up -d --build
```

Open http://127.0.0.1:8080 and sign in as `admin`. For remote access, use an SSH tunnel or a trusted HTTPS reverse proxy. The Compose service publishes to loopback and has a persistent `swarmdeck-data` volume. Keep that volume private and back it up to preserve saved sources, deployment metadata, and the GitHub credential encryption key. Socket access gives this dashboard administrative control of the manager.

Set `SWARMDECK_STACKS_DIR` to a host directory for local stack sources. Compose mounts it read-only at `/stacks`. Set `DOCKER_SOCKET` for direct execution with an alternate socket and mount that socket into the container if running through Compose.

## Deploy stacks

1. Open **Stacks**, create a stack or edit the source of an existing stack, and choose one source.
   - **Compose editor** stores the YAML in SwarmDeck.
   - **Mounted folder** loads `docker-compose.yml` or `docker-compose.yaml` from a directory relative to the mounted source root. Enter `.` to use the root.
   - **GitHub tag** loads the Compose path from an `owner/repository` and tag. For private repositories, enter a username and a PAT with read access to repository contents. SwarmDeck stores the source metadata and encrypted PAT in its SQLite volume. The Source page shows the saved repository, tag, Compose path, token status, and last deployed commit. A blank PAT retains the saved credential for the same repository and username. Clear the username to remove the saved credential.
2. Save the source and preview it. For GitHub, the preview displays the exact commit. Use **Validate** to run `docker stack config`.
3. Choose **Deploy** and confirm. SwarmDeck checks the preview against the current Compose file and Git commit, then runs `docker stack deploy`. Check the stack’s service and task views while Swarm converges.

For an existing stack, choose **Update in place** to keep services absent from the reviewed file, **Update and remove orphaned services** to prune those services, or **Replace stack** to validate the Compose file, remove the deployed resources, and redeploy. Replace causes downtime and keeps volumes by default. Turn on **Clear selected volumes during replacement** to scan nodes and explicitly select volumes to delete. Only existing, stack-labeled local volumes referenced by the deployed services and declared under their default stack-scoped name in the reviewed source are eligible. External, shared-driver, and volumes attached to unrelated containers are excluded. Use the same updated image for SwarmDeck and its node jobs. If the new deployment fails after removal, inspect the cluster and redeploy when the cause is resolved.

To tear down a deployed stack, open its **Source** page, choose **Remove deployed stack**, and confirm. Docker removes services and stack-owned networks, configs, and secrets. The saved source and volumes are retained. Preview and deploy the source to recreate the stack.

Deployments are manual. Updating a tag or a folder does not trigger a deployment. GitHub sources are bounded to 16 MiB compressed and 64 MiB extracted and support regular files and directories. Use stack files from trusted sources. For private container registries, Docker registry authentication is outside this release. Bind mount paths in service definitions must exist on the target Swarm nodes.

## Manage configs and secrets

Use **Configs** or **Secrets** to create a resource from pasted text or a file of up to 500 KiB. The GUI displays references from running service definitions. To rotate a config or secret, create a new version, update your Compose source to use it, redeploy, and remove the old version after it has no service references. Reference Swarm resources as `external: true` in Compose and keep secret values out of Compose files. Docker Swarm returns metadata and usage for secrets after creation.

The dashboard also supports scaling services, node scheduling changes, and recent logs. A standalone engine or worker can display local container data and logs.

## Demo and development

Run the demo directly from the production image:

```sh
docker build -t swarmdeck .
docker run --rm -e SWARMDECK_MODE=demo -p 127.0.0.1:8080:8080 swarmdeck
```

The demo uses sample inventory and temporary data. For local development with Node 22.12+ and Python 3.12+, run:

```sh
npm --prefix frontend ci
npm --prefix frontend run build
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
SWARMDECK_MODE=demo .venv/bin/python -m backend.server
```

A local Docker CLI enables Compose validation in the demo. Networks with a private CA can pass a host CA bundle to Docker BuildKit with `--secret id=build_ca,src=/path/to/ca-bundle.crt`. This only affects dependency installation during the build.

## Node jobs, volumes, and host metrics

Build and publish this same image to a registry that the Swarm nodes can pull from. Set `SWARMDECK_AGENT_IMAGE` to that image reference on the manager, preferably by digest. Use the same version for the dashboard and node jobs.

- In **Volumes**, choose a node or all nodes and select **Refresh volumes**. Each result shows the node, volume driver, and local container attachments. Create a named local volume on a selected node or remove an unused volume. Docker enforces its own in-use checks. Removing a volume deletes its data.
- To enable host metrics, set `SWARMDECK_HOST_METRICS=1` on the dashboard. Open **Host metrics**, select a node, and choose **Collect** to see CPU, memory, host disk, swap, network throughput, kernel, and uptime. Each snapshot shows its collection time. Disk capacity is measured on the filesystem containing `/etc` by default. Set `SWARMDECK_HOST_DISK_PATH` to an absolute directory on a different node filesystem, such as the Docker data directory, to measure it instead.
- Volume jobs mount the selected node’s Docker socket. If all worker sockets use an alternate path, set `SWARMDECK_WORKER_SOCKET` to that host path. Metrics jobs use read-only Linux host mounts.
- Jobs require a ready, active Linux node and a Docker Engine with support for replicated jobs. The manager pins each job by node ID, reads its JSON result via Docker task logs, and removes the job. A timed-out write can have an unknown outcome, so refresh the volume list before retrying. No inbound callback or persistent worker process is required.

## Networks and detail pages

**Networks** lists Swarm overlays and networks known to the connected Docker engine. Open a network to see its scope, driver, IPAM subnets, Swarm service references, and endpoints reported by that engine. Worker-local network inventory and network creation or removal are outside this view.

Resource details and creation forms have their own URLs. Use the back link or your browser history to return to the inventory.

## Configured targets and adapters

The main YAML is SwarmDeck's **system configuration**: it controls connections, capabilities, execution definitions, UI presentation, and authentication. Read the [complete configuration guide](docs/CONFIGURATION.md) for schemas, examples, storage modes, edit restrictions, and runtime settings. A [complete custom API example](docs/examples/http-environments.yaml) is included.

The original single-manager setup works without a config file. To use configured targets, start with [dashboard.example.yaml](dashboard.example.yaml), mount it as `/etc/swarmdeck/dashboard.yaml`, and set `SWARMDECK_CONFIG=/etc/swarmdeck/dashboard.yaml`. Mount the sockets and credential files referenced by that config. Use `auth.password_file` for a mounted password secret or set `SWARMDECK_PASSWORD` for development.

The example enables standalone Docker. Add a Swarm manager, an SSH host, or an upstream HTTP API as another target. Swarm never uses SSH to reach workers. SSH host metrics require `python3` on the remote Linux host and an OpenSSH-format identity readable by the dashboard. Enable `stacks`, `configs`, and `secrets` in each applicable Swarm target. The same YAML renderer serves configured targets and single-manager installs. Use `legacy_workspace: <swarm-target-id>` to associate pre-existing saved stacks and bookmark routes with that target. Other targets keep stack sources in separate subdirectories of the data volume. SwarmDeck creates a target’s SQLite store when a source is first saved.

The app discovers built-in adapters in `/app/backend/adapters` and additional packages in `/etc/swarmdeck/adapters` or `SWARMDECK_ADAPTER_DIR`. Mount additional adapters read-only and restart to load them. An adapter can register a connection, operation executor, and optional YAML files with operations and features. See the [architecture writeup](ARCHITECTURE.md) for the boundaries and the existing `backend/adapters/` packages for the actual config schema.

### Settings storage

Settings can validate supported target changes and test a target connection. Changes to top-level operations, features, authentication, or legacy-workspace settings currently require deployment and restart; see the configuration guide. Choose how supported edits apply:

- **File** is the default. Set `SWARMDECK_CONFIG_EDIT=1` and mount the enclosing directory writable for atomic saves. The preceding revision is retained next to it with a `.previous` suffix.
- **Swarm** uses `SWARMDECK_CONFIG_STORE=swarm` and `SWARMDECK_CONFIG_SERVICE` to select the dashboard service. The mount target defaults to `SWARMDECK_CONFIG` and can be overridden with `SWARMDECK_CONFIG_MOUNT`. The service update uses the manager socket, optionally overridden by `SWARMDECK_CONFIG_SOCKET`. Docker service rollback can restore the prior config attachment while its config still exists.
- **GitHub** uses `SWARMDECK_CONFIG_STORE=git` with `SWARMDECK_CONFIG_GIT_REPO` in `owner/repo` format. Set `SWARMDECK_CONFIG_GIT_BRANCH` and `SWARMDECK_CONFIG_GIT_PATH` as needed. `SWARMDECK_CONFIG_GIT_TOKEN_FILE` is a mounted credential. Creating pull requests requires repository Contents and Pull Requests write access. The running dashboard still boots from the mounted file, so arrange for merged revisions to update that mount and restart or redeploy it.

Authentication, adapter packages, and operation and feature definitions are deployment settings. They cannot be changed from the dashboard's Settings editor.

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
      user: dashboard
      identity_file: /run/secrets/production_ssh_key
      known_hosts_file: /etc/swarmdeck/known_hosts
      remote_socket: /var/run/docker.sock
    features: [overview, services, nodes, tasks, stacks, configs, secrets, networks, volumes, host_metrics]
    agent_image: registry.example.com/swarmdeck:0.3
    host_metrics: true
```

Mount the OpenSSH-format private key and a verified `known_hosts` file in the container. Set the private key mount to mode `0400` and make it readable by the dashboard process. The manager's SSH server must allow stream-local forwarding and the SSH account must be able to access the manager's Docker socket. A nonstandard SSH port can be set with `port`. The socket is private to the dashboard container. Use a separate target for each manager. Swarm reaches workers via the manager's Docker API.

Stack operations and the bundled Docker CLI use the selected manager connection too. The Swarm-backed Settings store still uses its deployment-side manager socket, configured separately with `SWARMDECK_CONFIG_SOCKET`.

## Docker actions and interactive terminals

See [Docker GUI action coverage](docs/DOCKER_ACTIONS.md) for the implemented action matrix, configuration examples, terminal behavior, and remaining CLI coverage.

Standalone Docker targets also expose **Compose projects** for discovery, saved inline/mounted sources, and reviewed lifecycle actions. Swarm task terminals use temporary node relay jobs when `agent_image` is configured. See the action coverage document for setup and constraints.

## View existing Compose files from the host

Optionally mount the host filesystem read-only and expose reported Compose files:

```sh
# Native Linux Docker host:
docker compose -f compose.yaml -f compose.host-files.yaml up -d --build

# Docker Desktop on macOS (reported paths under /Users):
docker compose -f compose.yaml -f compose.host-files.macos.yaml up -d --build
```

These optional overrides set `SWARMDECK_COMPOSE_HOST_ROOT=/mnt/host`. Native Linux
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
`SWARMDECK_COMPOSE_HOST_ROOT=/` without a container bind mount.

## Multi-environment dashboard

The home page (`#/environments`) summarizes all configured targets. Each environment
has its own snapshot, refresh button, feature links, and **Open workspace** action.
Search by label, target ID, or provider. Existing target and resource bookmarks
continue to work. Add environments under `targets` in the configured dashboard;
this page does not discover or create remote connections automatically.

Standalone Docker summaries show Compose projects, total/running/not-running
containers, and image counts when those features are enabled. Swarm overview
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

Adapters and custom features opt in using the existing feature operation and
JSONata expressions, for example:

```yaml
features:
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
and an optional destination `feature`. Environment summaries must use operations
without inputs and cannot be marked manual or on demand. Declare summaries only
for inexpensive read operations. They inherit each target's enabled features and
operation permissions; connection settings and credentials are not sent to the UI.

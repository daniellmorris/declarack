# Docker GUI action coverage

Declarack exposes operations through adapter YAML, not resource-specific JSX.
The table distinguishes implemented actions from candidates for broader Docker CLI coverage.

| Resource | Implemented | Remaining dedicated workflows |
| --- | --- | --- |
| Containers | Inventory and node-qualified details, typed create options, lifecycle actions, logs, stats and terminals on standalone Docker and eligible Swarm nodes. Standalone supports reviewed edit/replace/duplicate with retained backups. | Fully guided controls for every Docker setting, process list, filesystem diff/copy, attach-to-primary-process |
| Images (standalone) | List/inspect, formatted sizes, pull with target-scoped registry credentials, tag, non-force removal | Push, build, import/export, version detection, reviewed prune |
| Networks | Selected/all-node Swarm inventory/inspect; standalone bridge and Swarm overlay creation with expert options; worker-local attachment and removal, manager-routed overlay mutations | Guided IPAM and every driver option |
| Volumes | Inventory/attachments/inspect, explicit size collection, local create/remove, read-only directory/file browser; Swarm node jobs | Writable file manager, backup/restore wizard, general driver-options editor |
| Services (Swarm) | Inventory/inspect, scale/restart/remove, logs, versioned editing and rollback | Dedicated create-service form, guided controls for every service-spec field |
| Nodes (Swarm) | Inventory/inspect, availability, role and label editing; last-manager demotion protection | Complete Swarm initialize/join/leave, CA/autolock/token management |
| Tasks (Swarm) | Inventory/inspect, service/container relationships, node-local container terminal | Full placement visualizer; tasks remain scheduler-owned |
| Stacks (Swarm) | Inline/folder/general Git sources, preview/validation, deploy/update/prune/replace/remove, selected volume cleanup, private registry authentication, Git branch tracking | Deployment webhooks, deployment windows and migration wizard |
| Compose projects | Discovery, source adoption, inline/folder/Git sources and branch tracking, reviewed up/start/stop/restart/down and orphan handling | Overlays/.env editor and cross-host migration |
| Configs/secrets (Swarm) | Create, inspect metadata/usage, remove, config-content viewing | Guided reference rotation; Docker never returns secret contents |
| Engine/storage | On-demand usage snapshots | Reviewed bulk prune and complete event/history interfaces |
| Hosts (SSH) | On-demand metrics, configured commands and terminal | General host-device/filesystem administration; Swarm never SSHs to workers |

For workflow-by-workflow scope, see [the Docker/Swarm comparison](PORTAINER_PARITY.md).
Checks, destinations and application runtime state are separate from Docker's own
health-check definitions; see [monitoring coverage](COMPARISON.md#monitoring-with-uptime-kuma).

## Configured actions

### Expand resources from inventory

The **Stacks** inventory expands on demand into its services. Each service can
expand again into task/container rows with node, slot, current/desired state and
available task/terminal links. This is **stack → services → tasks/containers**;
pending tasks need not have a container, and historical tasks may remain visible.
Stack detail pages retain their separate related-resource sections.

On standalone Docker, **Compose projects** expands into the project's containers,
including stopped ones. The Service column shows each container's Compose service
label; standalone Compose services are not Docker Swarm service objects. Project
details retain container, network and volume sections. Explicit target configs
must include `compose` in `pages`; the default standalone setup already does.

Both hierarchies use adapter YAML `children` definitions and the generic related
table renderer. Child data is requested only when expanded, and the existing
operation permissions and target scope still apply. The resource/detail pages
remain directly navigable.

An operation defines execution and validated inputs in `backend/adapters/docker/operations.yaml`.
A view defines its UI in `views.yaml`. For example:

```yaml
- label: Pause container
  operation: containers.pause
  icon: pause
  help: Suspend all container processes without stopping them.
  confirmation: Suspend all container processes without stopping them.
  enabled_when: State = "running"
  row:
    id: Id
```

`enabled_when` is JSONata used for row-button availability. Docker still enforces
actual state and in-use checks at execution time. `icon`, `help`, and `variant`
control generic button presentation. Row buttons use accessible labels and native
tooltips; detail and create-page buttons retain visible text. Destructive actions
use `variant: destructive` and a modal confirmation showing the target resource.
Dialogs focus Cancel initially, contain keyboard focus, and support Escape before
execution. Creation uses dedicated pages.
`workflow.create_only` keeps create forms separate from inspect pages.

Enabled views determine the backend operation allowlist. An action can be
removed by overriding its view definition in deployment configuration; hiding
a button alone is not authorization. Internal terminal transport operations are
explicitly listed as hidden view actions so they remain part of that allowlist.

## Interactive container terminals

Open **Containers → Open terminal**. Select `/bin/sh`, `/bin/bash`, or
`/bin/ash` (it must exist in the image) and optionally an exec user. Connect runs
`docker exec -it` against the selected target's Unix socket or managed tunnel.
The default user is the container's configured user, with no privileged exec flag.
The shell does not change the container's main command.

The bundled Docker CLI and Python's POSIX PTY support provide the backend; xterm.js
renders the shell. Authenticated same-origin operations carry input, resize events,
and bounded output over short HTTP polls served by Cheroot.
Output stays in memory and is not written to application logs. There are at most
eight terminals per process, with five-minute cleanup after the last input/resize.
Disconnect and navigation close the local CLI connection; background commands
started inside the container may continue. There is no session reconnection or
cross-instance session sharing. Declarack supports one active controller.
Demo mode refuses terminal and image-pull execution.

On a Swarm target, Local containers terminals access containers visible to the
connected engine. For worker tasks, use Open node terminal from Tasks or the
service child rows. Worker containers also have an **Open terminal** action on
their inventory row, including containers created directly on the worker.
These paths use the temporary Swarm relay described below.

## Scope and verification

Container creation uses the image's command unless supplied in create options,
creates the container stopped, and requires an image already present. Pull the image first.
Image pull uses target-scoped registry credential files and has a 120-second
timeout. Configure registry profiles through Settings; see
[registry credentials and Git sources](REGISTRIES_AND_GIT_SOURCES.md). Without
profiles, the CLI uses `/etc/declarack/docker`.
Network creation defaults to a local bridge for standalone Docker and an
overlay for Swarm. In Swarm, direct local network creation to a selected node
or the manager. Overlay creation uses the manager.
Removal never forces deletion and container removal never deletes its volumes.

Unit tests exercise non-force requests, terminal command arguments, limits,
socket isolation, binary output, input size bounds, and versioned service restart.
Live smoke tests use disposable Alpine containers to verify interactive exec,
resize, and disconnect. Existing workloads are not used for mutation tests.

## On-demand volume sizes

In **Volumes**, choose **Collect volume sizes** to fetch inventory plus disk usage.
Inventory loads automatically when the Volumes page opens and when the top-level
**Refresh** button is pressed. Size measurement remains an explicit action.
Docker disk usage likewise loads automatically when its page opens. Sizes use
Docker's `/system/df?type=volume` response and display decimal MB/GB with the
collection timestamp. A measured empty volume shows `0 MB`; missing/unsupported
usage shows `Unavailable`, while inventory-only results show `Not collected`.
No size is inferred from a mount path, and unavailable values are never treated
as zero. Refreshing inventory clears the previous size snapshot.

On Swarm, collection runs as a read operation through the existing short-lived
node jobs, for one node or all selected nodes. Each result retains node identity;
node errors remain visible alongside successful results. Publish and configure
the updated image for both the dashboard and `DECLARACK_AGENT_IMAGE` before using
this new node-agent operation. No worker SSH is used.

The generic action renderer supports `immediate: true` for input-free read actions
and `result: replace` to render their response using the view's existing YAML
mapping. Failed size collection preserves the previous snapshot.

## Compact inventories, paging, and full inspection

Inventory tables default to compact spacing. Use **Compact / Comfortable** to
change density and **Columns** to reveal optional columns; preferences persist
in this browser. Resource names link to dedicated detail pages. Detail summaries
use a compact grid, and nested objects/arrays expand without crowding basic fields.

Tables page on the frontend with 10, 25, 50, 100, or 250 rows per page (default 25).
Search filters the complete fetched inventory before paging. Changing search or
page size returns to page one; pages clamp when results shrink. First/previous/
next/last controls and a visible row range show which results are displayed.
The full inventory is still fetched from Docker; pagination reduces rendering,
not backend payload size.

**Inspect JSON** explicitly fetches the complete, unprojected Docker inspect
response for containers, images, networks, volumes, services, nodes, tasks, configs,
and secrets. JSON is unmasked, including environment variables, labels, and driver
options. Docker itself does not return secret payloads. The summary APIs retain
their projections. JSON inspection is a configured, on-demand action, subject to
the enabled view allowlist. Volume inspect in Swarm uses a single-node job.

The explorer supports expandable nested trees, key/value search, expand/collapse,
plain JSON text, clipboard copy, and local JSON download. Copy/download always
include the entire response, even when the tree is filtered. No external JSON
viewer or new backend dependency is required. Swarm volume inspection requires
publishing the same updated image for the dashboard and its node jobs.

## Inventory sorting

Click a data-column header to sort ascending; click it again for descending.
Headers show a direction arrow and expose `aria-sort` for assistive technology.
Sorting applies after full-inventory search and before pagination, and returns
the table to page one. Missing values stay at the bottom in either direction.
Names use natural ordering (for example, node-2 before node-10).

Columns can define a JSONata `sort_value` separately from their displayed `value`.
Image/volume size columns sort by raw byte counts rather than their MB/GB labels.
Run the frontend sorting checks with
`node --test frontend/src/lib/sort-rows.test.mjs`.

## Stack associations and service child rows

Swarm stack detail pages include collapsible sections for services, tasks/container
identities, networks, configs, secrets, and declared volume references. Networks,
configs and secrets include both resources labeled with the stack namespace and
external resources referenced by its deployed service specs. Failures fetching one
resource group are shown without hiding successful groups. Volume references do
not assert that a local volume exists on a particular node; use node inventory.

Services expand into child rows in both the service inventory and stack resource
sections. Children are loaded only when expanded. They use Swarm task records to
show container IDs, node placement, slot, current and desired state, and errors,
including historical and pending tasks. IDs link to task details; the manager API
does not proxy inspect/exec for worker containers. No worker SSH is used.

Views declare `children` and `related` definitions containing an operation,
JSONata input mapping, rows and columns. Related sections can declare their own
children. These operations are included in the view allowlist and checked for
provider compatibility. The renderer is generic; stack association logic stays in
the Swarm backend. Related tables support search, sorting, and paging.


## Standalone Compose projects

Standalone targets can enable `pages: [compose, containers, images, networks,
volumes, disk_usage]`. The default target and example config include Compose.
Discovery uses `docker compose ls --all --format json`, with a Docker project-label
fallback if the CLI is unavailable. Stopped projects are included. Project detail
pages show related containers, networks and volumes, followed by source settings
and lifecycle controls, using the same YAML-driven renderer as stacks.

The **Management** column distinguishes **Discovered only** projects from those
**Managed by Declarack**. Open a discovered project, provide its original source,
then choose **Manage in Declarack**. Registration saves its source reference or
inline YAML; it does not deploy, restart containers, or move application data.
Keep the original project name and volume mappings.

**Source storage** identifies a **Mounted folder**, **Git repository**, or the
**Declarack database**.
Mounted-folder sources remain external: the detail page shows the mounted Compose
path, accessibility and dependency. Keep the folder mounted for previews and
lifecycle actions. An unavailable source mount does not stop running containers.
Inline YAML is stored in the database; referenced environment/build files and
host bind mounts remain separate dependencies. Application data volumes are
independent of either source-storage choice.

Save an inline Compose file, choose an explicitly mounted folder beneath
`stack_root` (or `DECLARACK_STACK_ROOT`), or select a Git repository and Compose
path. Git sources can [track a GitHub branch](REGISTRIES_AND_GIT_SOURCES.md#track-a-github-branch).
Preview resolves Compose configuration and
supplies a digest; up/update, start, stop, restart and down refuse a stale digest.
Up and down optionally remove orphaned project containers. Down retains volumes
and saved sources. Source files are private files under the target's data directory.
A destructive clear-volumes workflow is not
implemented in this version.

Docker's ConfigFiles label reports paths on the original Docker host. These are
metadata, not proof the dashboard can read those files. Existing projects can be
viewed without importing their sources, but lifecycle actions require an explicitly
saved accessible source. Relative bind mounts resolve from the dashboard's source
path; use matching absolute paths on the Docker host (or absolute bind paths in the
Compose file). External resources without project labels are not enumerated by the
project resource view. The runtime image includes the Compose CLI plugin.
BuildKit-only Compose build views require a separately mounted Buildx CLI
plugin; it is not bundled in the small default runtime. Standard deployments
using published images do not need that plugin.

## Swarm worker terminal adapter

Configure a Swarm target's `agent_image` to the same published image/digest as the
dashboard. Nodes must be able to pull it, including registry authentication where
needed. Open a running task's terminal through Tasks or a service/stack child row.

The `swarm.terminal` executor verifies the task is running, resolves its actual
container and node on the manager, and creates two per-session replicated jobs:
a socket-mounted relay pinned to the target node, and a socket-free bridge pinned
to the connected manager. They use an encrypted, internal, non-attachable overlay
with no published ports. A random session token authenticates the bridge to the
relay. The dashboard execs into the manager-local bridge; the bridge streams input,
output and resize events to the worker relay. No worker SSH, worker Docker TCP
listener, permanent agent, public callback, or WebSocket dependency is required.

The selected node and connected manager must both be ready, active Linux nodes;
a drained manager cannot schedule the temporary bridge. There are at most four
Swarm terminal sessions per dashboard process (within the generic eight-terminal
limit), five-minute input/resize idle cleanup, and a fifteen-minute relay lifetime.
Disconnect/error removes both jobs and retries overlay removal after endpoints
are released. Expiry labels allow the manager job cleanup loop to remove expired
services/networks after a dashboard restart. Shell processes/background commands
inside the target container can outlive a dropped exec connection. Terminal
sessions are process-local.

Live tests validated Compose lifecycle on disposable projects and the two-job
terminal transport, authentication path, input/output, resize and cleanup on the
local single-node Swarm. Separate physical worker hosts were not available for a
multi-host integration test; unit tests verify distinct worker/manager placement
and scope validation. Normal Swarm encrypted-overlay connectivity is required.


## Viewing discovered host Compose files

An optional read-only host mount enables **View host Compose files** on discovered
project pages. Set `DECLARACK_COMPOSE_HOST_ROOT=/mnt/host`, or `host_root` per target.
A reported `/srv/app/compose.yaml` maps to `/mnt/host/srv/app/compose.yaml`. Discovery
checks file metadata; file contents are read only by the explicit viewer action.
The viewer handles multiple reported config files without importing or deploying
them. Original files and the project's saved source remain unchanged.

Native Linux can use `compose.host-files.yaml` to bind `/` read-only at `/mnt/host`.
Docker Desktop macOS should use `compose.host-files.macos.yaml`, which preserves
`/Users/...` paths under `/mnt/host/Users/...`. Binding Desktop's `/` exposes the
Linux VM root and does not provide the original macOS Compose paths.

The reader confines resolved paths to the configured mount, opens components
without following replacement symlinks, permits regular UTF-8 files only, and
bounds each file to 512 KiB and combined content to 2 MiB (up to 16 reported files).
Missing files and read errors are returned per file. Remote SSH engine targets
never inherit the local global filesystem mapping; configure their own matching
mount explicitly. Host-root mounts are opt-in and may be narrowed to project roots.

## Real two-Swarm lab

The [multi-environment lab](../examples/multi-environment/README.md) runs two
independent Docker-in-Docker Swarms with one manager and worker each. It exercises
manager SSH tunnels, actual worker-scheduled services, host standalone inventory,
Prometheus/Grafana direct and SSH access, node-local volume jobs on all four nodes,
and an interactive terminal into a worker task through Swarm relays.

Container and network inventories can show a selected node or all nodes. Links
retain the owning node, so opening a worker resource, taking an action from
its detail page, and refreshing the page all use the same node.

| Swarm area | Where it runs |
| --- | --- |
| Containers | Create a stopped container from an image already on the chosen node. Inspect details or raw JSON, read logs or stats, open a terminal, start, stop, restart, pause, resume, rename, or remove a container on its owning node. |
| Networks | Create a local bridge, macvlan, or ipvlan network on a selected node. Inspect node networks and attach or detach local containers, including endpoint configuration. Remove unused local networks on their owning node. Manage shared overlay networks through the connected manager. |
| Volumes | Inventory and measure volumes across nodes. Create, inspect, browse files, and remove volumes on the selected node. |
| Hosts and tasks | Sample host metrics on the selected node. Task container inspection and terminal run on the node hosting the task. |
| Services, tasks, and nodes | Service settings, scaling, restart, rollback, removal, service logs, task metadata, and node administration go through the manager. Service and node actions can affect workers throughout the cluster. |
| Stacks, configs, and secrets | Deploy, update, and remove stacks through the manager. The manager also handles config and secret objects. Docker schedules stack workloads on eligible managers and workers. |

A direct action on a service task can cause Swarm to replace it. Edit the service
or stack for persistent changes. Node-local jobs require a Ready, Active node
that can start the Declarack helper image. Declarack's image management, engine disk usage,
Compose editor, and container duplicate/replacement editor are standalone Docker
workflows. Node-local creation in Swarm uses the node's existing images.

See the [scope and placement contract](CONFIGURATION.md#inventory-scope-and-action-placement).

## Task identity and relationships

Task lists and details resolve service names and node hostnames through batched
manager lookups. They show the task attempt, slot, image, container identity and
state; full IDs remain available in details and optional columns. Removed services
or nodes are labeled explicitly, and unavailable name lookups retain the task
with a context warning. Declarack helper tasks are excluded from the list.
**Inspect container** reads from the owning node through a short-lived job; an
old task can reference a container Docker has already removed. This action may
report unavailable rather than return container data. Task JSON inspection
continues to return the original manager task response.

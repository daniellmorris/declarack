# Portainer parity review: Docker Standalone and Swarm

Docker workflow comparison originally reviewed 2026-11-20 against Portainer's
online Docker documentation and Declarack's adapter definitions, execution code
and UI. Refreshed 2026-12-10 for current authorization, registry/Git sources,
notifications and node-inventory scope alongside the homepage comparison. This is a capability
review, not a claim that every supported operation has a dedicated end-to-end
integration test. Portainer documentation spans Community and Business views;
items explicitly documented as Business-only are noted. Kubernetes, Podman, and
Edge fleet management are outside this Docker/Swarm comparison.

**Declarack covers the core Docker/Swarm operating loop and extends it with
configurable API interfaces, checks and alerts.** It covers common
inventory, inspection, lifecycle operations, Compose/stack management, and remote
Swarm terminals. Advanced deployment editors, cluster-wide engine-resource
mutation, registry browsing/push, GitOps automation, and team/resource-level governance
remain gaps. Target-scoped operation roles, registry credential profiles and general
Git sources and automatic branch tracking for Swarm stacks and Compose projects are implemented. Recent additions include a **read-only volume file browser**, configurable
**multi-target operation pages**, and **reviewed service/node editing** built on
reusable workflow extensions. Network and container creation now accept structured
options. These improvements do not make the overall product equivalent to Portainer.

Legend: **Covered** = a shipped operation/UI handles the stated scope;
**Partial** = narrower scope or less complete UI; **Missing** = no first-class
shipped workflow. A Docker API endpoint being technically callable from custom
YAML does not count as a finished management view.

## Docker Standalone

Portainer reference: [Docker resource overview](https://docs.portainer.io/user/docker),
[container details](https://docs.portainer.io/user/docker/containers/view),
[advanced container settings](https://docs.portainer.io/user/docker/containers/advanced),
[edit/duplicate](https://docs.portainer.io/user/docker/containers/edit),
[statistics](https://docs.portainer.io/user/docker/containers/stats).

| Capability | Declarack | Actual scope / remaining gap |
| --- | --- | --- |
| Container inventory, details, full inspect JSON | Covered | Config-defined tables, detail fields, JSON inspection, search, sorting, page-size selection. |
| Start, stop, restart, pause, resume, rename, remove | Covered | Individual container actions with confirmations for destructive actions. |
| Create a container | Partial | Name/image fields now combine with typed expert Docker create JSON. Creation stays stopped and does not pull missing images. |
| Advanced create settings | Partial — expanded | Typed create-options JSON now supports command, env, ports, mounts, restart/logging policies, limits, devices, DNS, capabilities and health checks. Dedicated guided controls for all options are still missing. |
| Edit/replace or duplicate an existing container | Partial — implemented | Reviewed standalone cloning/replacement, retained backups, explicit recovery and tracked runs. Fresh-storage duplicate defaults; advanced JSON for many settings. Compose and Swarm use their deployment workflows. See [limits](RESOURCE_CLONING_AND_PLANS.md). |
| Interactive container console | Covered | Shell/user selection, interactive I/O and resize through Docker exec. |
| Attach to the primary container process | Missing | Exec terminal is not process attachment. |
| Container logs | Partial | Bounded log viewer with follow, pause, timestamp toggle and filtering. No log export. |
| Container statistics | Partial | Snapshot operation / raw data; not equivalent to live CPU, memory, network, I/O charts and process listings. |
| Container health | Partial | Inspect state exposes Docker health and health-check output; no full health-check editor or historical charts. |
| Commit a running container into an image | Missing | No shipped commit workflow. |
| Container webhooks | Missing | No external lifecycle/redeploy webhook endpoint. |

Portainer reference: [images](https://docs.portainer.io/user/docker/images),
[image building](https://docs.portainer.io/user/docker/images/build),
[pruning](https://docs.portainer.io/user/docker/images/prune-dangling-and-unused-images),
[networks](https://docs.portainer.io/user/docker/networks),
[volume browsing](https://docs.portainer.io/user/docker/volumes/browse).

| Capability | Declarack | Actual scope / remaining gap |
| --- | --- | --- |
| Image list, inspect, size display | Covered | Sizes formatted in MB/GB while sorting uses underlying bytes. |
| Pull, tag, remove images | Covered | Shipped standalone workflows/actions. |
| Build images from Dockerfile, upload, or Git | Missing | No image build UI or build-context management. |
| Import/export images | Missing | No archive workflow. |
| Registry credentials / push images | Partial | Named target-scoped credential profiles support image pulls, Compose up, Swarm stack deploy and service edits. Registry browsing and image push UI remain missing. |
| Detect newer image versions | Missing | No registry comparison indicator. |
| Prune dangling/unused images and build cache | Partial | Reviewed removal of selected dangling images and stopped standalone containers. No build-cache or volume pruning. |
| Network inventory, inspect, remove | Partial | Standalone engine inventory and selected/all-node Swarm inventory/inspection are available. Worker-local attachment and removal target the owning node. Overlay mutations use the manager. |
| Network creation | Partial | Driver/internal/attachable fields, bridge default on Standalone, overlay default in Swarm; expert JSON supports IPAM, labels, options and IPv6. No fully guided editor for every property. |
| Connect/disconnect containers to/from networks | Covered | Individual network actions. |
| Volume inventory, inspect, attachments | Covered | Local volume inventory with references to attached containers. |
| Volume size measurement | Covered | Explicit collection; unavailable data remains unavailable rather than zero. |
| Create/remove volumes | Partial | Basic local-driver creation; no general storage-driver/options editor. |
| Browse volume directories | Partial — added | Read-only directory navigation, file preview, and bounded downloads. No host-root mount is required. |
| Upload, rename, edit, delete volume files | Missing | Portainer provides upload/download/rename/delete. Declarack intentionally ships read-only browsing first. |
| Host system/device/filesystem management | Partial | Disk usage and configurable metrics; no general host device browser or root-filesystem management. |

Portainer's volume browser requires Swarm or its Agent according to the linked
documentation. Declarack uses short-lived helpers on Standalone and node-pinned
jobs in Swarm. Their deployment requirements and writable capabilities differ.

### Compose projects

Portainer reference: [stack deployment](https://docs.portainer.io/user/docker/stacks/add),
[stack inspection/editing](https://docs.portainer.io/user/docker/stacks/edit),
[migration/duplication/rename](https://docs.portainer.io/user/docker/stacks/migrate).

| Capability | Declarack | Actual scope / remaining gap |
| --- | --- | --- |
| Discover existing Compose projects | Covered | Docker Compose project discovery, project containers and source metadata. |
| View Compose YAML from host | Partial | Requires accessible reported host paths through an explicitly configured host mount, or a saved source. Docker labels do not contain the full Compose file. |
| Inline or mounted-folder Compose sources | Covered | Saved source, preview/validation, reviewed apply. |
| Start, stop, restart, up, down, remove orphans | Covered | Config-defined project workflow. |
| Git-backed standalone Compose projects | Covered | Supports named Git credentials, Git refs and automatic branch tracking. |
| Multiple Compose overlays | Missing | A project source points to a single Compose file. |
| Dedicated .env editing/import and deployment-variable management | Missing | Not a first-class project settings workflow. |
| Automatic Git polling and redeploy webhooks | Partial | Opt-in branch tracking polls GitHub and deploys the latest observed revision. No redeploy webhook. |
| Template catalog, deploy-from-template, save-as-template | Missing | Example system configurations are not an application-template catalog. |
| Cross-environment migration/duplicate/rename wizard | Missing | No purpose-built transfer workflow or persistent-data migration. |

## Docker Swarm

Portainer reference: [services](https://docs.portainer.io/user/docker/services),
[service configuration](https://docs.portainer.io/user/docker/services/configure),
[tasks](https://docs.portainer.io/user/docker/services/tasks),
[Swarm node details](https://docs.portainer.io/user/docker/swarm/details),
[cluster visualizer](https://docs.portainer.io/user/docker/swarm/cluster-visualizer),
[configs](https://docs.portainer.io/user/docker/configs),
[secrets](https://docs.portainer.io/user/docker/secrets).

| Capability | Declarack | Actual scope / remaining gap |
| --- | --- | --- |
| Services, nodes, tasks inventory and inspect | Covered | Tables, details, raw JSON, desired/running replica visibility. |
| Expand services into task/container rows | Covered | Task-based worker/container associations. |
| Scale, force restart, remove a service | Covered | Versioned service updates for supported actions. |
| Service logs | Partial | Bounded service and task logs with follow, pause, timestamp toggle and filtering. |
| Create a service with a dedicated form | Missing | Deploy through Compose stacks instead. |
| Edit service image, env, labels, mounts, ports, networks, secrets/config attachments | Partial — added | Version-checked YAML-defined editor with typed structured fields, preview and apply. Includes command/args, logging and health settings. More guided fields and remaining container-spec settings are still gaps. |
| Service resources, placement, update/restart policies | Partial | Live editor now supports placement, resource, restart/update-policy JSON with preview; not a guided control for every subfield. |
| Service rollback | Covered — added | Explicit-version rollback, previous-spec check, confirmation, Docker server-side rollback. |
| Service redeploy webhooks | Missing | No external webhook trigger. |
| Node availability (active/pause/drain) | Covered | Versioned node availability action. |
| Node role promotion/demotion and label editing | Covered — added | Version-checked role/labels/availability editor with preview; last-manager demotion is refused. |
| Initialize/join/leave Swarm, token/CA/autolock management | Missing | No complete cluster-administration interface. |
| Cluster topology/task placement visualizer | Missing | Tables/relations are available; no equivalent visualizer. |
| Remote worker container terminal | Covered | Task identity resolves node/container; same-image node-local relay jobs. Worker SSH is not used. |
| Cluster-wide container/image/network lifecycle management | Partial | Containers and networks have selected/all-node inventory, dedicated detail pages, node-local creation and actions. Overlay networks use the manager. Image inventory and anonymous pulls are available per node. Reviewed container replacement is a standalone-engine workflow. |
| Swarm overlay network creation/settings | Partial — added | Correct overlay default, driver and attachable controls, and expert create JSON. Existing networks still follow Docker’s immutability limits. |
| Configs and secrets list/create/remove/inspect | Covered | Swarm only. Docker does not return secret contents. Neither appears as native standalone Docker resources. |
| Per-node volume inventory/sizes/create/remove | Covered | Node-selected or aggregated reads through jobs. Writes select one node. |
| Per-node volume file browsing | Partial — added | Explicit single-node read-only job mounts the selected volume. No writable file manager. |
| On-demand node metrics | Covered | Same-image jobs aggregate node snapshots; no worker SSH or continuous metrics retention by default. |
| Host disks/PCI devices/root filesystem | Missing | No full host-management interface. |

### Swarm stacks and source persistence

Portainer reference: [stack sources, deployment options and GitOps](https://docs.portainer.io/user/docker/stacks/add).

| Capability | Declarack | Actual scope / remaining gap |
| --- | --- | --- |
| Inline YAML, mounted folder, HTTPS/SSH Git source | Covered | Stack workflow separates source settings from reviewed deployment; new Git sources use named credential profiles; GitHub-tag creation is removed. |
| Private Git repository access | Covered | Named target-allowed credential profiles authenticate HTTPS/SSH retrieval. Profiles may be inline or file-backed; legacy encrypted PAT records are retained historically. |
| General Git ref/branch/provider support | Covered | HTTPS/SSH repository URLs support branches, tags and full commit IDs, with target-scoped credential references. |
| Deploy/update/remove/replace, selected volume cleanup, orphan cleanup | Covered | Reviewed source digest, deployment and cleanup workflow. |
| Stack services/tasks/networks/configs/secrets/volume references | Covered | Related-resource views distinguish ownership/references; declared volume references are not physical node inventory. |
| Private image registry authentication | Covered | Separate target-scoped registry profiles support private image pulls and stack deployment with worker auth forwarding. Git credentials do not authenticate registries. |
| Automatic GitOps, webhooks, deployment windows | Partial | Opt-in GitHub branch polling deploys tracked stacks. Redeploy webhooks and deployment windows remain gaps. |
| Relative Git-repository bind mount provisioning | Missing | No equivalent of Portainer's documented Business-only relative-path provisioning. |
| Application templates and cross-target migrations | Missing | Examples/config merging are different capabilities. |

## Platform and governance gaps

References: [registries](https://docs.portainer.io/admin/registries),
[Business RBAC](https://docs.portainer.io/admin/user/roles),
[authentication](https://docs.portainer.io/admin/settings/authentication).

Declarack has local database-backed accounts, target-scoped operation roles,
revocable cookie sessions with CSRF protection, native file/self-signed TLS,
credential profiles, reviewed configuration changes, multi-target dashboards and
operation pages, persisted checks, and Apprise failure/recovery notifications.
Named roles grant explicit foreground operations on explicit targets; they are
not resource-label policies or team ownership. Settings, credentials, checks,
batches, bulk execution and background mutation plans remain Administrator-only.
Delegated user managers cannot grant authority beyond their own.
See [the current permission contract](AUTHORIZATION.md).

Selected read-only dashboards and check status/history can be published without
login through explicit anonymous configuration. This is opt-in publication, not
an automatic public view of all resources or checks.

Portainer's broader team/resource ownership, LDAP/AD/OAuth integration,
registry browsing/push workflows and comprehensive audit governance remain gaps.
Declarack's account activity records and actor metadata on operation plans are
not a complete resource audit log. Environment grouping is not an access boundary.
HTTP Basic Auth, automatic certificate renewal/ACME and controller HA are not
implemented. See [accounts and TLS](USERS_AND_TLS.md),
[notifications](NOTIFICATIONS.md), and [storage](STORAGE.md).

No Portainer-equivalent server backup/restore wizard, Edge fleet provisioning,
offline infrastructure snapshots or persistent worker-agent lifecycle management
is claimed. The browser playground's offline support concerns simulated data;
it is not an offline snapshot of production infrastructure.

See [the product comparison](COMPARISON.md) for where Declarack, Uptime Kuma and
Portainer fit together. This page intentionally does not claim complete parity.

## Recommended next work

1. Extend the new reviewed service editor with more guided field types and remaining
   service settings (for example user, working directory, hostname/DNS), then add a
   dedicated service creation flow. Rollback and basic editing are now shipped.
2. Expand guided controls on the shipped standalone edit/replace/duplicate flow;
   retain its explicit data/network handling and recovery checks.
3. Extend the shipped target-scoped registry profiles with registry browsing and
   explicit image-push workflows. Keep registry and Git authentication separate.
4. Make container/image/network node scope explicit everywhere; add selected-node
   operations before claiming cluster-wide engine management.
5. Extend reviewed disk cleanup to build cache with clear eligibility and storage estimates.
6. Add deployment webhooks before a full
   GitOps controller; general Git refs/providers for Swarm stacks already ship.
7. Expand the file browser to writable operations only with clear permissions,
   overwrite checks, confirmations, and backup expectations.
8. Extend operation-based roles with team/resource policies and comprehensive
   resource audit history before claiming tenant isolation.

A single percentage would hide material differences. Track individual workflows,
node scope, source modes, and governance separately.

## Repository evidence

- `backend/adapters/docker/{views,operations,compose-views,compose-operations}.yaml`
- `backend/adapters/docker/{adapter,compose,volume_files}.py`
- `backend/adapters/swarm/{views,operations,workspace-views,workspace-operations}.yaml`
- `backend/adapters/swarm/{adapter,inventory,terminal,terminal_relay}.py`
- `backend/adapters/ssh/{adapter.py,views.yaml,operations.yaml}`
- `backend/adapters/swarm/stacks.py`, `backend/sources/git.py`, and
  `backend/adapters/docker/credentials.py` (source/deploy and credential execution)
- `backend/{terminal_sessions,file_tree,batches,checks}.py and backend/adapters/docker/node_agent.py`
- `frontend/src/features/{resources,workflows,operations,auth,settings}/` and
  `backend/auth/{policy,authorization}.py`

See [framework workflow extensions](FRAMEWORK_WORKFLOWS.md) for the reusable capabilities behind these additions.

Recent framework additions: [reviewed bulk actions, filters, CSV/JSON export, opt-in refresh and multi-source charts](TABLES_BULK_AND_CHARTS.md). These do not add continuous statistics history, bulk rollback or unrestricted node scope.

## Scope and implementation references

The registry/Git and node-inventory additions are incorporated into the tables
above. See [registry/Git setup and persistence](REGISTRIES_AND_GIT_SOURCES.md),
[roles and operation permissions](AUTHORIZATION.md), and
[the inventory scope contract](CONFIGURATION.md#inventory-scope-and-action-placement)
for current configuration and execution boundaries.

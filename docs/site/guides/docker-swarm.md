# Manage Docker and Swarm

Choose the connection and view set that matches the engine. A standalone view
of an engine does not initialize, leave or otherwise change its Swarm membership.

## Scope matters

| Workflow | Standalone Docker | Swarm |
| --- | --- | --- |
| Application deployment | Compose projects | Stacks and services |
| Native configs/secrets | Not available | Swarm resources |
| Container and network inventories | Connected engine | Selected/all node jobs with Node column and partial failures |
| Container lifecycle / network mutations | Connected engine | Node-local container and network actions; cluster-wide overlay changes and service actions use the manager |
| Images and disk usage | Connected engine | Use a separately configured standalone-engine target |
| Volumes | Connected engine and local helpers | Selected-node or aggregated Swarm jobs |
| Host metrics | Configure an SSH target for Linux host metrics | On-demand Swarm node jobs |
| Container terminals | Docker exec on the engine | Same-image node relay jobs for worker-local containers and service tasks |

Open a worker-local container from **Containers**, or open a task container from
**Tasks**. Declarack connects to the manager and runs a relay on the owning node.
An optional SSH tunnel connects Declarack to the manager. Use service actions
to manage the desired state of Swarm task containers.

## Services and stacks

Find **Stacks** under **Workspace**, beside **Cluster overview**. Service
details support reviewed specification edits, version checks and rollback
where Docker has a previous specification. Stack workflows handle inline,
folder and general HTTPS/SSH Git sources, plus deploy/update/remove/replace and explicit
cleanup choices. Update the stack source for stack-managed services so a later
redeploy does not undo direct edits.

Git credentials fetch the repository. Registry credentials pull private images.
Use **Deployment status** to inspect the latest run and confirm recovery after
pushing a corrected commit. See [Git branch tracking](../docs/REGISTRIES_AND_GIT_SOURCES.md#track-a-github-branch).

## Standalone replacement and duplication

Open a container's dedicated detail page, select **Edit / replace** or **Duplicate**,
adjust fields, then review and confirm. Dynamic image suggestions use local image
inventory; they do not pull missing images. New-container forms can select a
primary network through the same generic option mechanism.

Replacement retains the original as a stopped backup with automatic restart disabled.
Failure recovery attempts to restore the original; uncertain replacement shutdown
leaves the original stopped for inspection. Duplicates default to stopped state,
fresh storage and no published host ports. Neither flow automatically deletes
containers or volumes. Writable-layer changes are not copied, and shared-data
changes cannot be rolled back by restoring a container specification.

Read [recreation guarantees and limits](../docs/RESOURCE_CLONING_AND_PLANS.md)
before using this workflow on persistent applications.

## Bulk actions and storage

Select rows, choose a bulk action and inspect eligible/skipped resources before
confirming. The server re-reads inventory and runs eligible operations once each.
Failures are recorded separately; there is no automatic bulk rollback or mutation retry.
Docker continues to enforce in-use resource constraints.

Volume file browsing is read-only and node-specific. Size collection is explicit;
unavailable measurements remain unavailable. Missing values must not be interpreted
as zero. [File and fleet workflows](../docs/VOLUME_BROWSER_AND_BATCHES.md) describe
helper requirements and limits.

[Full action matrix](../docs/DOCKER_ACTIONS.md) ·
[Real manager/worker lab](../examples/multi-environment/README.md)

Swarm stack sources now also support general HTTPS/SSH Git URLs with branches,
tags or commit IDs and target-scoped credential references. Registry credentials
can be forwarded to workers for private images. See [registry credentials and Git sources](../docs/REGISTRIES_AND_GIT_SOURCES.md) for configuration and limits.

## Diagnose a rollout by node

Open a service to see the deployed image, replica counts, and the manager's rollout
state and message. Expand **Rollout tasks** to see the most recent attempts first,
with their node, image, and failure reason. Open an attempt for container details
and task logs when Docker created a container. Use **Roll back service** when the
service has a previous Docker specification. For a tracked stack, update its
source as well so the next Git deployment applies the intended image.

Add `swarm_images` to an existing Swarm target's `pages` to open **Swarm →
Node images**. Select a node or **All nodes** to compare tags, image IDs, and
digests. An unavailable node appears in collection status alongside results
from healthy nodes. **Pull to node** asks you to confirm the selected node
and image reference. It uses an anonymous pull on that node. For private
images, use the stack or service deployment workflows with registry credentials.

**Load logs** on containers and services and **Load task logs** on a task open
the latest 100 lines when supported by the Docker logging driver. Select
**Follow logs** to refresh that bounded window, **Pause** to stop, or filter the
displayed lines and toggle timestamps. A task rejected before container creation
has no container logs. Its error is shown in the rollout instead.

## Reclaim standalone Docker disk space

Add `docker_cleanup` to an existing standalone target's `pages` to open
**Engine → Disk cleanup**. Select dangling images or stopped standalone
containers and review the exact resources before confirming. Estimated space
excludes shared image layers. The list excludes images used by containers and
containers managed by Compose or Swarm. Declarack rechecks eligibility before
each unforced removal. Container writable data is deleted and volumes are
retained.

# Manage Docker and Swarm

Choose the connection and feature set that matches the engine. A standalone view
of an engine does not initialize, leave or otherwise change its Swarm membership.

## Scope matters

| Workflow | Standalone Docker | Swarm |
| --- | --- | --- |
| Application deployment | Compose projects | Stacks and services |
| Native configs/secrets | Not available | Swarm resources |
| Container and network inventories | Connected engine | Selected/all node jobs with Node column and partial failures |
| Container lifecycle / network mutations | Connected engine | Connected manager engine; worker task management uses services |
| Images and disk usage | Connected engine | Use a separately configured standalone-engine target |
| Volumes and host metrics | Local helper operations | Selected-node or aggregated Swarm jobs |
| Container terminals | Docker exec on the engine | Task placement plus same-image node relay jobs |

A worker terminal is not SSH into that worker. Declarack connects to the manager,
resolves the task's node/container and runs a node-local relay job. An SSH tunnel
may connect the controller to the manager without changing this rule.

## Services and stacks

Service detail pages support reviewed specification edits, version checks and
rollback where Docker has a previous specification. Stack workflows handle inline,
folder, general HTTPS/SSH Git sources and legacy GitHub tags, plus deploy/update/remove/replace and explicit
cleanup choices. Update the stack source for stack-managed services so a later
redeploy does not undo direct edits.

A GitHub source credential authenticates source retrieval. It does not authenticate
image pulls from a private container registry. Review the current source/ref limits
in [the coverage review](../docs/PORTAINER_PARITY.md) before planning GitOps.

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

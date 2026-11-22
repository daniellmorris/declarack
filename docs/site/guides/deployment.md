# Deployment and persistence

The application image contains Python, the built frontend and required Docker/SSH
clients. The documentation site is a separate static build; none of its packages
are installed in the runtime image.

## Production essentials

Use a strong application password, persist `/data`, mount only the sockets/files
your targets need, and put remote access behind your normal HTTPS access controls.
The repository Compose file binds port 8080 to loopback. Basic Auth without HTTPS
is appropriate only for a trusted local/tunneled connection, not exposed transport.

There is one installation-wide Basic Auth identity. Environment groups do not
supply per-user permissions. SSO, teams and granular RBAC are not implemented.

## Match the controller and node image

In Swarm, publish the same image for the controller and node-local jobs. Set
`DECLARACK_AGENT_IMAGE` to that reference, preferably an immutable registry digest.
Every participating node must be able to pull it. The build workflow reports the
published digest; a controller-local image alone is not a registry deployment.

Node jobs require compatible Linux engines and eligible ready/active nodes.
Metrics remain on demand by default. Worker SSH is not part of Swarm collection.

## What to persist

| State | Location / requirement |
| --- | --- |
| System configuration | Mounted file/folder or chosen deployment-managed source |
| Stack/Compose sources, checks, operations and configuration revisions | Shared database: SQLite `/data/state.sqlite` by default, or configured PostgreSQL |
| Git/registry and installation credential references | Mounted files or Docker secrets |
| Table preferences | Browser storage; separate from server backups |

[Database setup, legacy import and backend transfer](../docs/STORAGE.md) explains
what is stored, how to upgrade previous installations, and what remains external.
Back up the database, system configuration and operator-managed mounts together.
Stop SQLite writers or use a consistent SQLite backup method; use PostgreSQL
backup tools for PostgreSQL. The legacy encryption keys are included in the new
database, alongside the encrypted source credentials.

## Configuration storage choices

Folder storage supports atomic GUI source-file saves and new integration fragments.
File storage supports its existing restricted settings edits. Git storage opens
configuration pull requests; merging does not itself update a running mount.
Swarm config storage updates the controller service's config attachment and redeploys
it. Their bootstrap requirements and edit restrictions are in the
[system reference](../docs/CONFIGURATION.md#settings-editing-and-storage).

## One controller for local persisted services

Checks and operation plans are process-owned, with SQLite or PostgreSQL storage. Do not treat
multiple controllers sharing a data volume as a distributed scheduler or queue.
A backend restart marks abandoned plans interrupted when inspected; it does not
resume them automatically. Inspect resources and run metadata before retrying.

Existing health sources and persisted checks are distinct from outbound alerting:
Declarack currently records local alarm/recovery state but does not send notifications.

[Runtime variable reference](../docs/CONFIGURATION.md#runtime-environment-variables) ·
[Upgrade compatibility](../docs/RENAMING.md)

# Deployment and persistence

The application image contains Python, the built frontend and required Docker/SSH
clients. The documentation site is a separate static build; none of its packages
are installed in the runtime image.

## Production essentials

Use a strong first-administrator bootstrap password, persist the database and
required local files, and mount only the sockets/files your targets need. The
repository Compose file binds HTTP port 8080 to loopback. For remote access use
native TLS or an HTTPS reverse proxy with explicit immediate-proxy trust.
HTTP remains available for local development.

Local accounts sign in with cookie sessions. Administrators have full installation
access; other users can receive target-scoped operation roles. Environment groups
do not grant access. SSO, team/resource ownership and per-resource argument policies
are not implemented. Bootstrap inputs seed an empty user database only; later
password changes belong in **Settings → Users** or host recovery. See
[roles and operation permissions](../docs/AUTHORIZATION.md).

See [administrators, sessions and TLS](../docs/USERS_AND_TLS.md) for first-account
files, recovery, cookie/CSRF clients and the breaking Basic Auth migration. Native
TLS uses `DECLARACK_TLS=files` with mounted certificate/key paths, or
`DECLARACK_TLS=self-signed` with persisted `/data/tls` identity. The default TLS
port is 8443, so adjust container port mappings. Certificates load on restart;
there is no ACME or automatic renewal. Behind a TLS proxy, configure
`DECLARACK_TRUSTED_PROXIES` with explicit IPs/CIDRs to recognize HTTPS and set Secure
cookies. Only one forwarded proto/client hop is trusted; host/prefix are not.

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
| System configuration | Active/saved database revisions; mounted files or other providers are import/publication sources |
| Administrators, hashed sessions, login limits, Stack/Compose sources, checks, operations and configuration revisions | Shared database: SQLite `/data/state.sqlite` by default, or configured PostgreSQL |
| Git/registry and first-account bootstrap credential references | Mounted files or Docker secrets; existing users do not depend on bootstrap password files |
| Native TLS identity | Persist `/data/tls` for self-signed mode; remount certificate/key files for `files` mode, including with PostgreSQL |
| Table preferences | Browser storage; separate from server backups |

[Database setup, legacy import and backend transfer](../docs/STORAGE.md) explains
what is stored, how to upgrade previous installations, and what remains external.
Back up the database, system configuration and operator-managed mounts together.
Stop SQLite writers or use a consistent SQLite backup method; use PostgreSQL
backup tools for PostgreSQL. The legacy encryption keys are included in the new
database, alongside the encrypted source credentials.

## Configuration storage choices

GUI edits save database revisions for every source provider. Folder imports keep
multiple logical documents and support new integration fragments; single-file
imports keep one document. Local write-back, GitHub pull requests and Swarm config
publication are separate source-publication workflows. Publishing does not activate
the saved database revision. See the
[system reference](../docs/CONFIGURATION.md#settings-editing-and-storage).

## One controller for local persisted services

Checks and operation plans are process-owned, with SQLite or PostgreSQL storage. Do not treat
multiple controllers sharing a data volume as a distributed scheduler or queue.
A backend restart marks abandoned plans interrupted when inspected; it does not
resume them automatically. Inspect resources and run metadata before retrying.

Persisted checks record local failure/recovery state and can send
[Apprise notifications](../docs/NOTIFICATIONS.md) to configured destinations.
Activate both the destination and the check's notification routing before expecting
alerts. Notification delivery also supports one active controller.

[Runtime variable reference](../docs/CONFIGURATION.md#runtime-environment-variables) ·
[Upgrade compatibility](../docs/RENAMING.md)

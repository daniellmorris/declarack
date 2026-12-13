# Database storage

## Active system configuration

![Saved and active database configuration revisions](site/assets/screenshots/database-configuration.jpg)

The database is now authoritative for system configuration as well as runtime
state. Individual YAML documents retain their original text and folder paths in
immutable revisions under the `framework.configuration` document namespace. A
small state record points to the **saved** and **active** revisions. Saving a GUI
draft does not change the running system. **What will go live?** compares the
active revision with the selected saved revision before **Activate saved changes**
applies it. A restart loads the active database revision, including when import files
are absent.
Pending saved changes remain available after restart but are not applied silently. Routing
one notification destination to several checks commits all affected documents as
one saved revision, even when each check is defined in a different YAML file.

```yaml
environment:
  DECLARACK_CONFIG: /etc/declarack/config
  DECLARACK_CONFIG_FORCE_LOAD: "0"
  DECLARACK_CONFIG_WRITE_BACK: "0"
  DECLARACK_CONFIG_EDIT: "1"
volumes:
  - declarack-data:/data
  - ./config:/etc/declarack/config:ro
```

This is a deployment fragment; retain your normal authentication and target mounts.

| Setting | Behavior |
| --- | --- |
| Both flags off (default) | Import the configured source only when the database has no configuration; later starts use the active database revision. GUI saves stay in the database. |
| `DECLARACK_CONFIG_FORCE_LOAD=1` | Validate and import the configured source on every startup. Files take precedence over both saved and active GUI revisions. Invalid/unreadable source fails startup without replacing the previous active revision. |
| `DECLARACK_CONFIG_WRITE_BACK=1` | Before activating a GUI revision, write its documents back to the local configured file/folder. Requires an existing source, writable directory mount and appropriate permissions. Saving alone does not write files. |
| Both flags on | Startup loads files; GUI activation writes changes back so the next startup imports them. |
| `DECLARACK_CONFIG_EDIT=0` | Disable GUI document editing. Editing defaults to enabled for database-managed configuration. |

The two import/write-back flags require an explicit `DECLARACK_CONFIG` path.
Without one, first startup seeds the database with the detected local Docker/Swarm
configuration and exposes logical documents to the GUI. Importing a single YAML
file preserves single-document editing; importing a folder retains folder-style
editing and Add integration. Mounting source files read-only does not prevent
DB-only GUI editing; set `DECLARACK_CONFIG_EDIT=0` when that is desired.

Settings shows saved/active revisions and pending activation. **Review import from
files → Import & activate** explicitly replaces database configuration after a
source diff and revision check. **Export documents** returns JSON containing each
logical path and its original YAML text, plus the saved revision. To recreate a
folder, write each document's `yaml` to its relative `path`. Export never includes
contents of externally referenced secret files. Restoring revision history still
loads a draft, which must be reviewed, saved and activated.

The source snapshot used for import is retained as the write-back baseline.
External edits cause a conflict rather than an overwrite. Multi-document
write-back uses a database journal and atomic replacement of each file; it is not
an atomic filesystem/database transaction. Interrupted publication retains the old
active revision and retries on activation or startup before any forced import.
If a file contains an external edit, recovery stops: reconcile each affected file
to its pre-activation or proposed contents, then retry. Fix mount/permission errors
before retrying. Do not run another controller against a partially published tree.
File deletions during write-back are unsupported; GUI operations currently add or
update documents. Writable directory mounts are required even for a single file,
so atomic replacement works. Concurrent external filesystem writers still require
operator coordination; filesystems do not provide the database's compare-and-swap.

Configuration snapshots retain 20 historical revisions per installation source.
Immutable document revisions referenced by that history, the active/saved pointers,
or the import/recovery baseline are retained; unreferenced ones are pruned.

Git and Swarm-config providers remain import/publication sources. **Publish to
source provider** uses their existing pull-request or service-config workflow.
Publication does not replace the local active pointer. Import the updated source
explicitly or use startup force-load. Automatic `WRITE_BACK` is supported only
for local file/folder sources, so publishing a PR cannot be mistaken for updating
its branch. Authentication/legacy workspace changes still require restart with
an appropriate source import. None of this enables multiple active controllers.

For normal DB-managed operation, back up the **database plus mounted credentials
and external application folders**. YAML import files are useful exports/seeds;
they are no longer required for restart unless force-load/write-back is enabled.
An older database with no configuration record imports its source once at next
startup; the prior configuration history and runtime records are retained.


Declarack uses SQLAlchemy Core and Alembic with two supported backends:

- **SQLite** by default: one controller, `/data/state.sqlite`, no database server.
- **PostgreSQL** when configured: the same stores and operations, using psycopg.

PostgreSQL is tested alongside SQLite in CI. Other SQLAlchemy dialects are not
currently supported or advertised. No ORM or external queue is required.

## Select a backend

SQLite requires no new setting. The repository Compose deployment persists its
`/data` directory using the `declarack-data` volume. `DECLARACK_DATA` changes the
runtime directory. An explicit SQLite URL must use an absolute path:

```text
DECLARACK_DATABASE_URL=sqlite:////data/state.sqlite
```

For PostgreSQL, set **one** of these bootstrap environment variables:

```text
DECLARACK_DATABASE_URL=postgresql+psycopg://user:password@database:5432/declarack
DECLARACK_DATABASE_URL_FILE=/run/secrets/declarack_database_url
```

The second option reads a mounted single-line file containing the URL; it does
not put database credentials in system YAML. URL-encode reserved characters in a
username or password. The connection-string setting is deployment configuration,
not a live-editable Settings field. Restart the controller after changing it or
its mounted URL file. Both drivers ship in the application image.
Provision the PostgreSQL database and account first. Use your normal PostgreSQL
TLS options in the URL and grant schema/table migration permissions.

For example, an override for the repository Compose deployment can contain:

```yaml
services:
  declarack:
    environment:
      DECLARACK_DATABASE_URL_FILE: /run/secrets/declarack_database_url
    secrets:
      - declarack_database_url
secrets:
  declarack_database_url:
    file: ./secrets/database-url
```

This example expects an existing reachable database; it does not install one.
Keep the base deployment's authentication, socket and application source mounts.
For Swarm, provision the URL as a Docker secret using the same container path.

## What the database owns

| State | Representation |
| --- | --- |
| Administrators and scrypt password hashes | `users` |
| Hashed opaque session tokens and expiry | `user_sessions` |
| Serialized account-write coordination | `auth_control` |
| Hashed username/client login-throttle buckets | `login_limits` |
| Bounded account audit events | Generic documents in `framework.auth.audit`; newest 1,000 retained, newest 100 exposed by the activity API |
| Check state, pauses and bounded results | `checks`, `check_history` |
| Multi-step operation/recovery records | `operation_runs` |
| Configuration editor source snapshots | `configuration_snapshots` |
| Swarm source metadata and legacy encrypted PATs | Documents in `swarm.stacks`, scoped by target |
| Legacy PAT encryption keys | Binary documents in `swarm.credentials`, scoped by target |
| Standalone Compose source definitions and inline YAML | Documents in `docker.compose`, scoped by target |
| Adapter-owned small files/documents | Namespaced versioned binary documents, maximum 2 MiB each |

Keys for legacy encrypted PATs now travel with those records in database backup
and transfer. Database access therefore protects both ciphertext and its key;
this is not encryption independent of database access. New Git/registry profiles
continue to reference external files/secrets instead of copying their values into
source records.

The database does not own Docker's volumes or application data. It also does not
replace mounted system configuration, Git configuration publication, Swarm config
attachments, external Compose folders, auxiliary files or mounted credential
sources. Back up those resources separately.

Inline Compose YAML is materialized into a local working file as needed. Deleting
that cache does not delete the saved source. Mounted-folder sources still need
their referenced filesystem available on the controller. Git checkouts and registry
auth files remain temporary. Arbitrary host files and large backups are not
implicitly uploaded to the document store.

## Upgrade an existing data directory

Existing databases are never silently ignored or overwritten. Stop the old
controller, back up the complete data directory, then import its previous stores
into an **empty** destination using the new image/environment:

```sh
python -m backend.storage import-legacy --source /data
```

`--source` is the old directory. The destination is selected by
`DECLARACK_DATABASE_URL` / `_FILE`, or defaults to `/data/state.sqlite`. Use
`--data /another/runtime-directory` if needed. The import reads old SQLite files
and Compose source files, copies their records and encryption keys in one database
transaction, and leaves the originals unchanged. It supports the historical
`swarmdeck.sqlite` filename too. Missing optional stores are allowed; malformed
records fail the import and roll back copied data. Existing destination records
cause refusal, rather than merging or overwriting.

For a named-volume Compose deployment, after building the new image and stopping
the controller, a one-off container with the same volume and environment can run
that command. Keep the old files until backups and application verification are
complete. The controller detects legacy files without an import marker and tells
you to import before using storage; this prevents an accidental empty-state upgrade.

On ordinary startups, embedded Alembic migrations upgrade the selected schema.
Migration `0002` adds `users`, `user_sessions`, `auth_control` and `login_limits`;
first-account bootstrap runs only if the users table is empty. Account passwords
use `scrypt:32768:8:3`; sessions store token hashes, not raw cookie tokens.
Accounts are independent of YAML revisions and target credential profiles.
The operator can also run:

```sh
python -m backend.storage upgrade
```

Future schema changes belong in new migration revisions. Review migrations and
back up state before upgrading an installation.

## Move between SQLite and PostgreSQL

Stop the controller and ensure both databases are backed up. Put the full source
and destination URLs in mounted single-line files, then run:

```sh
python -m backend.storage transfer \
  --source-url-file /run/secrets/source_database_url \
  --destination-url-file /run/secrets/destination_database_url
```

The command copies every framework table, including versioned binary documents,
source records, encryption keys and all four authentication tables, into an empty
destination transaction. Account hashes, session expiries, login limits and retained account audit documents
travel with the transfer; private TLS files do not. The command preserves check-history sequence IDs and prepares the PostgreSQL sequence for
subsequent inserts. The source remains unchanged. Identical URLs and nonempty
destinations are refused. Change the controller's database setting only after
successful transfer, then verify account login, checks, source previews and
history. This is an offline data transfer, not live database replication or
continuous synchronization.

## Adapter storage contract

Adapters receive a storage factory in `services['storage']`. It returns a
framework-owned `Storage` with SQLAlchemy Core connection/transaction access and
`documents(namespace, scope)`. Domain-specific records and behavior remain in the
adapter. For example:

```python
storage = services['storage']()
files = storage.documents('example.adapter', target['_storage'] or '__default__')
revision = files.put_json('source', {'repo': 'example/project'}, expected_revision=None)
source = files.get_json('source')
files.put_json('source', {**source, 'ref': 'main'}, expected_revision=revision)
```

Namespaces and target scopes isolate records. `expected_revision=None` requires a
new document; an existing revision requires a matching saved version. Conflicts
return an operation error instead of overwriting another editor's changes.
Documents expose binary content and metadata; adapters should serialize only what
they own, and avoid storing temporary files or credential values unnecessarily.
Operations can participate in a shared transaction through the provided
connection. Framework relational tables use Core expressions; migrations retain
explicit schema snapshots.

## Execution and availability boundaries

**Both modes currently support one active controller.** An external database does
not coordinate schedulers, operation ownership, terminals or local locks across
replicas. Checks and multi-step runs still have process/local-directory ownership;
restart inspection marks abandoned runs interrupted rather than resuming their
side effects automatically. Terminal sessions, tunnels and in-memory previews
remain ephemeral.

With PostgreSQL, `/data` can be ephemeral for the database-backed records above;
it still holds local working files, locks and generated TLS identity. Persist
`/data/tls/cert.pem` and `/data/tls/key.pem` in self-signed mode so restart does not
change client trust. File-mode TLS certificates/keys remain external mounted files.
TLS identity is not stored in the database or copied by database transfer.
Persist or remount anything
operator-managed there, such as custom folder sources. System configuration,
external secrets and Docker state keep their own persistence requirements.

Back up SQLite while stopped or with a consistent SQLite backup procedure. Back
up PostgreSQL using PostgreSQL tools. A database outage stops durable operations;
the application does not silently fall back to a fresh local SQLite database.

## Storage verification

CI starts a disposable PostgreSQL service and runs the same repository contracts
against SQLite and PostgreSQL. Locally, set `DECLARACK_TEST_POSTGRES_URL` only to a
dedicated disposable test database, then run
`python -m unittest backend.tests.test_storage`. These integration tests clear
that database's framework tables; never use an installation database for them.

<figure class="docs-screenshot" markdown="1">

[![Configuration history retained after importing the existing SQLite stores into the shared database.](site/assets/screenshots/database-history.jpg){ loading=lazy }](site/assets/screenshots/database-history.jpg)

<figcaption>Existing configuration revisions remain available for restoration into a draft after migration.</figcaption>
</figure>

## Credential profiles

Named credential definitions are part of configuration documents. Entered values
therefore persist in the database, history, exports, and optional write-back files.
Mounted-file profiles persist only references. Inline SSH keys/known-hosts are
materialized privately under temporary directories for OpenSSH and are disposable.
Environment bootstrap inputs remain deployment settings. A named bootstrap profile
is configuration and shares its history/export behavior; it is used only to seed
the first administrator, not to rotate existing account passwords. See
[credential management](CREDENTIALS.md).

## Authentication and TLS backups

Back up authentication tables with the database; they include administrator
password hashes, hashed sessions and throttle state. The generic documents table
also holds bounded `framework.auth.audit` account events without secrets; these
are included in database backup/transfer, not YAML exports. Protect restored copies as
installation-wide credentials. Restore generated self-signed TLS files separately
from `<DECLARACK_DATA>/tls` (normally `/data/tls`); the private key must remain
`0600`. File-mode TLS keys/certificates and credential secret mounts also need
separate backup/rotation. Database-backed configuration exports contain inline
bootstrap profile values but never the contents of externally referenced files.
See [account recovery and TLS lifecycle](USERS_AND_TLS.md).

### Authorization records

Active role definitions are part of active system configuration. Account role IDs
and the one-time legacy-administrator migration marker use `framework.auth.roles`
versioned documents in the account database. Hashed, expiring terminal ownership
leases use `framework.auth.leases`. These use existing shared storage and transfer
contracts; there is no additional database or file-based authority. See
[authorization](AUTHORIZATION.md) for revocation, retention and replica limits.

## Notification delivery storage

Migration `0003` adds the notification outbox and bounded delivery history. Alert
records commit with health transitions. The existing backup/transfer contract
includes this table. No URLs or secret contents are copied into delivery records;
inline URLs remain part of configuration. See [notifications](NOTIFICATIONS.md) for
retention, retries and at-least-once delivery guarantees.

## MCP access tokens

Named MCP credentials use shared versioned documents under `framework.auth.mcp`,
scoped by administrator ID. Only hashes and metadata are stored; configuration
exports do not include them. Account password/role changes, disable, session
revocation and host recovery delete that account's MCP token records. Database
backups/transfers retain valid tokens, so protect restored copies as credentials.
See [MCP setup](MCP.md).

# Database storage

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
source records and encryption keys, into an empty destination transaction. It
preserves check-history sequence IDs and prepares the PostgreSQL sequence for
subsequent inserts. The source remains unchanged. Identical URLs and nonempty
destinations are refused. Change the controller's database setting only after
successful transfer, then verify checks, source previews and history. This is an
offline data transfer, not live database replication or continuous synchronization.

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
it still holds local working files and locks. Persist or remount anything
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

[![Configuration history retained after importing the existing SQLite stores into the shared database.](site/assets/screenshots/database-history.png){ loading=lazy }](site/assets/screenshots/database-history.png)

<figcaption>Existing configuration revisions remain available for restoration into a draft after migration.</figcaption>
</figure>

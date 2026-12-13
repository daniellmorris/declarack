# Configuration folders and reload

System configuration is now database-managed. A folder is imported once into
logical database documents; its merge rules remain unchanged. To reimport after
external edits use **Settings → Configuration → Review import from files**, or set
`DECLARACK_CONFIG_FORCE_LOAD=1` for startup imports. GUI edits save database
revisions and **Activate saved changes** applies them. Enable
`DECLARACK_CONFIG_WRITE_BACK=1` to write files before activation. Source mounts may
be read-only for DB-only editing. See [authority, flags and recovery](STORAGE.md#active-system-configuration).
The filesystem mechanics below describe source import/write-back and the original
file provider, rather than a requirement to maintain live YAML files for DB mode.


`DECLARACK_CONFIG` accepts either one YAML file or a directory. A directory is
simply **one large configuration merge**. Its files are not independent packages
and their directory names have no special meaning. After merging, Declarack
validates the same targets, operations, views, pages, and authentication model
used by a single-file installation.

## Start with the example

The image includes `/app/configurations/folder-example`; the repository copy is
[configurations/folder-example](../configurations/folder-example/README.md). It contains:

```text
folder-example/
  00-system.yaml
  10-targets/host.yaml
  20-pages/engine.yaml
  90-overrides.yaml
```

Use it directly in an image by setting
`DECLARACK_CONFIG=/app/configurations/folder-example`, or copy it into an editable
host directory and mount that directory:

```yaml
services:
  declarack:
    environment:
      DECLARACK_CONFIG: /etc/declarack/config
    volumes:
      - ./my-config:/etc/declarack/config:ro
```

This is a deployment override used with the repository's base `compose.yaml`.
Keep its password, Docker socket, and data configuration. A read-only container mount is sufficient for source import and DB-only GUI
editing. Optional write-back requires a writable directory mount. Editing defaults
to enabled; `DECLARACK_CONFIG_EDIT=0` disables it.

## Exact merge rules

1. Find `.yaml` and `.yml` files recursively beneath the configured directory.
2. Ignore hidden files/directories such as `.git`, and non-YAML files such as
   editor temporary files and `.previous` backups.
3. Sort by relative path, case-sensitively, then load in that order.
4. Merge mappings recursively. A later scalar, list, or different type replaces
   the earlier value at that key.
5. Validate the resulting single configuration before using it.

For example:

```yaml
# 10-targets/host.yaml
targets:
  host:
    label: Original label
    connection: docker_socket
    socket: /var/run/docker.sock
    pages: [containers, images]
```

```yaml
# 90-overrides.yaml
targets:
  host:
    label: My Docker host
    pages: [containers]
```

The result retains the connection and socket, replaces the label, and enables
only `containers`. Lists do **not** concatenate. Overriding columns, actions,
cards, or view lists means supplying the complete desired list.

Each file is a normal root configuration fragment. A file under `targets/` still
needs its `targets:` wrapper; no section is inferred from its filename. You can
keep related target/operation/view/page definitions together in one file or
split them among several. A commented-out/empty document contributes nothing.

There is no include syntax, environment interpolation, deletion marker, or special
merge directive. `null` is a value, not a delete instruction. Duplicate YAML keys
inside one file fail; repeated keys across files follow the merge rules above.
YAML `<<` merge keys are not supported by the system-config parser. Custom IDs
still must not collide with built-in adapter IDs/definitions.

Limits are 256 YAML files and 1 MiB combined source contents. File symlinks must
resolve within the configured folder; symlink directories are not traversed.
A dedicated config directory avoids accidentally loading unrelated YAML files.

## Reload workflow

For GUI changes: edit a logical document, review the full merge, save the reviewed
configuration, then **Activate saved changes**. Source/effective diffs and digest
checks protect the exact reviewed change. Saving does not apply it.

For external file changes: edit/add/remove the import files, then use
**Review import from files → Import & activate**. Review compares source and saved
documents; the import replaces saved and active configuration after validation.
A plain activation does not read external file changes. Alternatively,
`DECLARACK_CONFIG_FORCE_LOAD=1` imports files on every startup. Invalid imports
retain the prior database revision; force-load failure stops startup.

Activation can update targets, operations, views, pages, checks and configured
forms using adapters already loaded at startup. Connection tests remain separate
from structural validation. Authentication/legacy workspace changes and adapter
code, mounts, ports or process environment changes require restart/deployment.
There is no automatic watcher or reconciliation loop.

## Single-file and storage compatibility

Folder imports retain ordered logical document paths. Select an existing document
or **New file** to edit it. Relative visible `.yaml`/`.yml` paths, including nested
folders, are supported; traversal and hidden paths are rejected. Combined source
limits remain 256 documents and 1 MiB. The merged preview is read-only.

GUI edits default to enabled. Set `DECLARACK_CONFIG_EDIT=0` to disable them. A
writable filesystem mount is required only for optional source write-back, not
for database-only document editing. Write-back uses conflict detection and a
recovery journal; see [the storage contract](STORAGE.md#active-system-configuration).

Single-file imports retain one logical document and the protected-definition
policy for `operations`, `views`, `integration_templates` and `auth`. Those
single-document definitions change through source import, while folder documents
support reviewed definition editing and new fragments. Add integration requires
folder-style documents. Check/destination forms can edit either layout.

GitHub and Swarm config providers remain single-file import/publication sources.
GUI saves use the database; publishing to those providers is a separate explicit
action and does not activate a database revision.

## Try a new Grafana view in the real lab

The [multi-environment lab](../examples/multi-environment/README.md) now generates
its five-target configuration under `runtime/config/` and loads that directory.
After building/updating its Declarack container, copy the supplied optional fragment:

```sh
cp examples/multi-environment/optional/grafana-health.yaml \
   examples/multi-environment/runtime/config/50-grafana-health.yaml
```

Open Settings and use **Review import from files → Import & activate**. You get a new **Grafana health**
view and a **Grafana status** custom page, backed by the real Grafana `/api/health`
response. No frontend rebuild is needed to load that definition. This is a complete
example of one fragment adding an operation, view, target capability, and page.

Delete that extra import file and review/import again to remove the additions. The example's overridden
Grafana view list explicitly retains its existing dashboard inventory view.
`lab.py configure` regenerates the five base fragments but preserves extra files
such as this one; later overrides continue to take precedence.

## Reload API

For authenticated clients:

```text
GET  /api/v1/settings
GET  /api/v1/settings/activation-preview/{saved_revision}
GET  /api/v1/settings/activation-preview/{saved_revision}/diff
POST /api/v1/settings/reload
     Content-Type: application/json
     X-Declarack-Action: 1
     {"revision": "revision-returned-by-the-read"}
```

Folder reads include ordered logical `files` (`path`, original `yaml`), merged
`yaml`, saved `revision`, `active_revision`, `pending_activation`, `directory: true`,
`editable` and `reloadable`. Reads expose
administrative configuration and use the same authentication as Settings. The reload endpoint activates the saved revision; it does not read new disk
contents. Source import uses `POST /api/v1/settings/import/review` and
`POST /api/v1/settings/import/activate` with the reviewed digest. Errors retain the
current model. See [the endpoint catalog](site/api/endpoints.md).

## Diagnose a target connection

Use **Edit connection** on a target card, or **View connection settings** when
the card reports a load error. The form uses installed integration templates for
the current connection type. It shows the saved value and effective YAML document
for each supported field. Choose a document to edit its fields; if the fields
you need come from different documents, review and save each document separately.

See the [connection editor screenshot](site/assets/screenshots/connection-editor.jpg)
for an example with fields supplied by two documents.

**Test draft connection** probes the proposed target without changing what is
running. **Test again** on a failed card probes the active target. Use **Review
connection changes**, save, then activate the saved revision. A guided save
normalizes YAML formatting in the edited document and leaves the other documents
alone. Use the YAML editor for fields or connection types without a guided form.

## Reviewed edits and recovery

Settings now offers **Review & save file** and **Review new file**. Review
validates the proposed full merge, shows the source-file diff and effective
merged-config diff, and allows inspecting the proposed merged YAML. Saving
checks the revision again; concurrent source changes require a fresh review.
Saving writes a database revision. Before selecting **Activate saved changes**,
read **What will go live?**. The preview compares the active and saved revisions
and shows changed entries across the installation, including changes saved from
other pages since the last activation. Document-only changes appear separately.
Choose **View full configuration diff** for the merged YAML comparison. The diff
can expose inline credentials. Refresh if the saved revision changed while the
page was open. Authentication and legacy-workspace changes can require a restart.

**Revision history** keeps up to 20 source snapshots per local configuration
source in the shared database (`/data/state.sqlite` by default, or PostgreSQL). Persist
that database to retain history across container replacement; see [storage](STORAGE.md).
History begins with the first save through the reviewed editor, including the
pre-edit content. Imports and managed integration saves use configuration history too. Source snapshots include all current YAML files, but restore operates
on one selected file: **Restore to draft**, review, save, then activate. Restored
content is validated against the other files as they exist now. This is not an
atomic rollback of an entire folder, and it does not remove newly added files.
Git and Swarm-config publication remains separate from database revision history.
Drafts remain in the open page. The editor asks before discarding a draft when you navigate away. Activation checks the saved revision shown in the editor and rejects stale requests.

### Comparing historical revisions

In Settings → History, choose a source file and saved revision to see its changes
against the **current saved configuration**. Removed lines (`−`) belong to the
current file; added lines (`+`) belong to the selected historical revision. The
baseline excludes unsaved editor drafts and may differ from the active runtime
configuration when saved changes have not been activated. Large diffs are bounded
and explicitly marked as truncated. Comparing never saves or activates changes;
**Restore to draft** still requires review, save and activation.

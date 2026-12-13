# Work with a configuration folder

For the model, hierarchy diagrams and a complete example, start with
[How configuration fits together](../start/configuration-model.md). For environment
forms, use **Settings → Home & environments** and follow the
[structured editing workflow](../start/configuration-model.md#the-operator-workflow).

Use a folder when you want editable source files and guided integration setup.
It is one system configuration assembled from ordered fragments, not a collection
of independent plugin installations.

## Current save and activation behavior

The database owns configuration. The file/folder below seeds an empty installation;
GUI edits save logical documents in the database. **What will go live?** compares
the saved revision against the active revision, including pending changes from
other Settings pages. Use **View full configuration diff** for details, then
choose **Activate saved changes** to apply that revision. Use **Review import
from files** after external edits, or set
`DECLARACK_CONFIG_FORCE_LOAD=1` to import at each startup. Enable
`DECLARACK_CONFIG_WRITE_BACK=1` for GUI activation to update local files. Both
flags default off. A writable source mount is only required for write-back, not
DB-only editing. See [storage and recovery](../docs/STORAGE.md#active-system-configuration).
The screenshots below use the current database-managed configuration workflow.

## Find configuration in Settings

Open **Settings** to see connections, accounts, notifications, navigation, and
configuration. Choose **Configuration** under **Advanced configuration** to work
with YAML, or **Revision history** to compare and restore saved files.

[![Settings overview showing links grouped by task](../assets/screenshots/settings-overview-desktop.jpg){ loading=lazy }](../assets/screenshots/settings-overview-desktop.jpg)

[See how the Settings sections wrap on a narrow screen.](../assets/screenshots/settings-overview-mobile.jpg)

## Start from the supplied example

From the repository root:

```sh
cp -R configurations/folder-example my-config
```

Create a deployment override named `compose.local-config.yaml`:

```yaml
services:
  declarack:
    environment:
      DECLARACK_CONFIG: /etc/declarack/config
      DECLARACK_CONFIG_EDIT: '1'
    volumes:
      - ./my-config:/etc/declarack/config
```

Start it alongside the base Compose file, which supplies the password, socket and
persistent data volume:

```sh
export DECLARACK_PASSWORD='choose-a-strong-local-password'
docker compose -f compose.yaml -f compose.local-config.yaml up -d --build
```

Open the GUI on port 8080. **Settings** should list source files and show **New
file**, document editing and **Activate saved changes**. A read-only source mount
can seed the database; GUI saves do not require source write access unless
write-back is enabled.

## Add an integration

1. Open **Targets → Add integration**.
2. Choose the transport/system template. Enter a unique target ID and display name.
3. Supply paths as seen *inside the Declarack container*. Mount SSH keys, known_hosts
   and credential files before referencing them.
4. Select an existing environment ID, enter a new ID, or leave it blank.
5. Review the generated YAML and optionally test the connection.
6. Save, then activate configuration. **Edit saved YAML** opens the new fragment directly in Settings.

The wizard saves a new logical document in the database and preserves existing documents. A failed connection
test does not prevent storing an intentionally offline target. Review and save
still require a valid merged configuration. Review the generated source path and effective merged configuration before saving.
Optional source publication remains separate from database editing.

### Walk through a Custom HTTP API integration

These captures use the [local training API](../tutorials/api-interface.md) on your
host and the folder-backed tutorial instance. Choose **Custom HTTP API** and use
`training-copy`, `Training copy`, origin `http://127.0.0.1:9010`, endpoint `/apps`,
rows `items`, and environment `tutorial`. This adds a separate connection to the
same synthetic API. In a container deployment, use an address reachable from that
container instead of this host-process loopback address.

<figure class="docs-screenshot" markdown="1">

[![Add integration catalog with Docker, Swarm, SSH and HTTP templates.](../assets/screenshots/integration-catalog.jpg){ loading=lazy }](../assets/screenshots/integration-catalog.jpg)

<figcaption>Start at Targets → Add integration. Choose the template that matches the connection you want to create. Select the image to open it at full size.</figcaption>
</figure>

<figure class="docs-screenshot" markdown="1">

[![Custom HTTP API form filled with training-copy, local API origin, apps endpoint, items rows expression and tutorial environment.](../assets/screenshots/integration-fields.jpg){ loading=lazy }](../assets/screenshots/integration-fields.jpg)

<figcaption>Enter a unique Target ID, display name, API origin, endpoint and JSONata rows expression. The target ID also appears in the proposed new file path. Select the image to open it at full size.</figcaption>
</figure>

<figure class="docs-screenshot" markdown="1">

[![Generated HTTP integration YAML with a Connection passed status and Save integration button.](../assets/screenshots/integration-review.jpg){ loading=lazy }](../assets/screenshots/integration-review.jpg)

<figcaption>Review configuration validates the full merge. Test connection checks reachability; a passed test does not save or apply the target. Select the image to open it at full size.</figcaption>
</figure>

<figure class="docs-screenshot" markdown="1">

[![Saved integration document with Activate saved changes and Edit saved YAML controls.](../assets/screenshots/integration-saved.jpg){ loading=lazy }](../assets/screenshots/integration-saved.jpg)

<figcaption>Save integration stores the document in the database. Check What will go live? and choose Activate saved changes to apply it, or Edit saved YAML to inspect it in Settings. The default custom API template starts with a generic Resource column; customize its YAML columns for your API. Select the image to open it at full size.</figcaption>
</figure>

## Understand the merge

Paths sort case-sensitively. Mappings merge recursively. Lists and scalar values
are replaced by later values. For example, a later `pages: [containers]`
replaces an earlier view list; it does not append to it.

A simple convention is system settings first, targets next, pages/checks afterward,
and deliberate overrides last. Generated integration files use sequential names
under `zz-integrations/` to preserve successive environment membership updates.

## Edit, save and activate deliberately

- Select a document, edit its YAML, then choose **Review & save file**.
- Inspect the source diff and effective merged configuration, then **Save configuration**.
- Choose **Activate saved changes** to apply the saved revision. Saving alone leaves
  the previous active configuration running, including after restart.
- If another writer changed the saved revision, read configuration again before retrying.
- External file edits require **Review import from files**. Activation writes back
  only when `DECLARACK_CONFIG_WRITE_BACK=1` is explicitly enabled.

The merged preview is read-only because values may come from several documents.
History retains reviewed document snapshots in the configured database; restoring
one loads a draft and does not immediately save or activate it.

<figure class="docs-screenshot" markdown="1">

[![Settings source editor with 20-checks.yaml selected, editable YAML, a draft notice and enabled Review & save file button.](../assets/screenshots/config-edit.jpg){ loading=lazy }](../assets/screenshots/config-edit.jpg)

<figcaption>Select a source file rather than Merged configuration. Editing creates a draft; Review &amp; save file opens a diff before Save configuration stores it in the database. This example only changes the comment above the tutorial check. Select the image to open it at full size.</figcaption>
</figure>

<figure class="docs-screenshot" markdown="1">

[![Settings after saving a document with a saved revision waiting for activation.](../assets/screenshots/config-saved.jpg){ loading=lazy }](../assets/screenshots/config-saved.jpg)

<figcaption>The saved revision is waiting for activation. The running configuration remains unchanged. Select the image to open it at full size.</figcaption>
</figure>

<figure class="docs-screenshot" markdown="1">

[![Settings merged configuration with matching saved and active revisions.](../assets/screenshots/config-reloaded.jpg){ loading=lazy }](../assets/screenshots/config-reloaded.jpg)

<figcaption>Activate saved changes applies the saved database revision. Settings returns to the merged read-only preview. Select the image to open it at full size.</figcaption>
</figure>

## Create another file

Choose **New file**, provide a relative `.yaml` path and enter a configuration
mapping. **Review new file** validates the entire proposed merge and displays source
and effective-config diffs. **Save configuration** creates a logical document without overwriting an
existing path; activate afterward to apply it.
The empty mapping shown below is a harmless starting point; replace it with your
actual definitions before creating a useful view, page or check.

<figure class="docs-screenshot" markdown="1">

[![New configuration file form with relative path 30-notes.yaml, an empty YAML mapping, Review new file and Cancel buttons.](../assets/screenshots/config-new-file.jpg){ loading=lazy }](../assets/screenshots/config-new-file.jpg)

<figcaption>New file adds a logical configuration document after review and save. Cancel exits without creating a file. Select the image to open it at full size.</figcaption>
</figure>

## Test all targets

Choose **Test all connections** to see a separate Passed/Failed result for every
target in the displayed configuration. Testing does not save or apply changes.

<figure class="docs-screenshot" markdown="1">

[![Settings connection test results with Training API, Staging API and Training copy all passing.](../assets/screenshots/config-connections.jpg){ loading=lazy }](../assets/screenshots/config-connections.jpg)

<figcaption>Each row includes both the target label and ID, plus the connection result. This capture follows the extra training-copy integration above. Select the image to open it at full size.</figcaption>
</figure>

[Exact merge and save rules](../docs/CONFIG_FOLDERS.md) ·
[Template and form reference](../docs/TEMPLATES_AND_DYNAMIC_FORMS.md)

## Review and restore revisions

Select a source file and choose **Review & save file** after editing. Inspect
the source diff, expand **Effective merged configuration diff**, or inspect
**Preview merged configuration**. Choose **Back to editing** to adjust the draft,
or **Save configuration** and then **Activate saved changes** to apply it.

Open **Revision history**, choose an earlier snapshot, and select **Restore to
draft**. This loads the selected file without writing or applying it. Review
and save it through the same flow. History retains 20 snapshots per document
and needs a persistent data directory. See the [recovery rules](../docs/CONFIG_FOLDERS.md#reviewed-edits-and-recovery) for retention and provider limits.

The review screen compares the proposed document with the current saved revision.

<figure class="docs-screenshot" markdown="1">

[![Configuration review showing the file diff and effective merged target-label change.](../assets/screenshots/config-review.jpg){ loading=lazy }](../assets/screenshots/config-review.jpg)

<figcaption>The current editor shows both the exact file change and its effect after all fragments merge.</figcaption>
</figure>

## Start from an example

Open **Example snippets** in Settings to search by task or filter by category.
Examples cover targets, custom API tables, confirmed actions, environment groups,
multi-target dashboards, checks, and SSH fleet operations. The right pane explains
what to adapt and links to prerequisite examples. **Copy YAML** copies the selected
fragment; it does not change the editor or the running configuration. Paste into
**New file** or merge it into an existing draft, then review, save and activate.
Prerequisites belong in separate source files unless their mappings are explicitly
merged. The [snippet library](snippets.md) publishes the same YAML in the docs.

<figure class="docs-screenshot" markdown="1">

[![Configuration snippets filtered to Checks, showing a JSON health check, its prerequisite, and the Copy YAML button.](../assets/screenshots/config-snippets.jpg){ loading=lazy }](../assets/screenshots/config-snippets.jpg)

<figcaption>Search examples or filter by category. Each snippet includes prerequisites, adaptation notes and copyable YAML.</figcaption>
</figure>

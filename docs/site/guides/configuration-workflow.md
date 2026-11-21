# Work with a configuration folder

Use a folder when you want editable source files and guided integration setup.
It is one system configuration assembled from ordered fragments, not a collection
of independent plugin installations.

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
file**, file editing and **Reload configuration**. If the directory is mounted
read-only, external edits/reload still work but GUI saves do not.

## Add an integration

1. Open **Targets → Add integration**.
2. Choose the transport/system template. Enter a unique target ID and display name.
3. Supply paths as seen *inside the Declarack container*. Mount SSH keys, known_hosts
   and credential files before referencing them.
4. Select an existing environment ID, enter a new ID, or leave it blank.
5. Review the generated YAML and optionally test the connection.
6. Save, then reload. **Edit saved YAML** opens the new fragment directly in Settings.

The wizard adds a new file and preserves existing source files. A failed connection
test does not prevent storing an intentionally offline target. Review and save
still require a valid merged configuration. Single-file, Git and Swarm-config
storage retain their existing editing workflows; wizard saves currently require a folder.

### Walk through a Custom HTTP API integration

These captures use the [local training API](../tutorials/api-interface.md) on your
host and the folder-backed tutorial instance. Choose **Custom HTTP API** and use
`training-copy`, `Training copy`, origin `http://127.0.0.1:9010`, endpoint `/apps`,
rows `items`, and environment `tutorial`. This adds a separate connection to the
same synthetic API. In a container deployment, use an address reachable from that
container instead of this host-process loopback address.

<figure class="docs-screenshot" markdown="1">

[![Add integration catalog with Docker, Swarm, SSH and HTTP templates.](../assets/screenshots/integration-catalog.png){ loading=lazy }](../assets/screenshots/integration-catalog.png)

<figcaption>Start at Targets → Add integration. Choose the template that matches the connection you want to create. Select the image to open it at full size.</figcaption>
</figure>

<figure class="docs-screenshot" markdown="1">

[![Custom HTTP API form filled with training-copy, local API origin, apps endpoint, items rows expression and tutorial environment.](../assets/screenshots/integration-fields.png){ loading=lazy }](../assets/screenshots/integration-fields.png)

<figcaption>Enter a unique Target ID, display name, API origin, endpoint and JSONata rows expression. The target ID also appears in the proposed new file path. Select the image to open it at full size.</figcaption>
</figure>

<figure class="docs-screenshot" markdown="1">

[![Generated HTTP integration YAML with a Connection passed status and Save integration button.](../assets/screenshots/integration-review.png){ loading=lazy }](../assets/screenshots/integration-review.png)

<figcaption>Review configuration validates the full merge. Test connection checks reachability; a passed test does not save or apply the target. Select the image to open it at full size.</figcaption>
</figure>

<figure class="docs-screenshot" markdown="1">

[![Saved integration fragment with Reload configuration and Edit saved YAML controls.](../assets/screenshots/integration-saved.png){ loading=lazy }](../assets/screenshots/integration-saved.png)

<figcaption>Save integration creates the fragment. Choose Reload configuration to apply it, or Edit saved YAML to inspect it in Settings. The default custom API template starts with a generic Resource column; customize its YAML columns for your API. Select the image to open it at full size.</figcaption>
</figure>

## Understand the merge

Paths sort case-sensitively. Mappings merge recursively. Lists and scalar values
are replaced by later values. For example, a later `features: [containers]`
replaces an earlier feature list; it does not append to it.

A simple convention is system settings first, targets next, pages/checks afterward,
and deliberate overrides last. Generated integration files use sequential names
under `zz-integrations/` to preserve successive environment membership updates.

## Edit and reload deliberately

- Edit a selected file, then choose **Save file**. The prior source is retained as
  `.previous`; saving does not apply it.
- Choose **Reload configuration** to validate the entire source and apply it.
- If another writer changed a file, read source files again before retrying a save.
- Authentication and legacy-workspace changes require restart. Adapter code changes
  also require restart; ordinary YAML definitions can be reloaded from the folder.

The merged preview is read-only because its values may come from several files.
A `.previous` file is a preceding-source backup, not a full revision history/rollback UI.

<figure class="docs-screenshot" markdown="1">

[![Settings source editor with 20-checks.yaml selected, editable YAML, a draft notice and enabled Save file button.](../assets/screenshots/config-edit.png){ loading=lazy }](../assets/screenshots/config-edit.png)

<figcaption>Select a source file rather than Merged configuration. Editing creates a draft; Save file writes it. This example only changes the comment above the tutorial check. Select the image to open it at full size.</figcaption>
</figure>

<figure class="docs-screenshot" markdown="1">

[![Settings after saving a file with File saved. Reload configuration to apply it status.](../assets/screenshots/config-saved.png){ loading=lazy }](../assets/screenshots/config-saved.png)

<figcaption>The save status confirms the disk write. The running configuration is unchanged until you reload. Select the image to open it at full size.</figcaption>
</figure>

<figure class="docs-screenshot" markdown="1">

[![Settings merged configuration with Configuration reloaded status.](../assets/screenshots/config-reloaded.png){ loading=lazy }](../assets/screenshots/config-reloaded.png)

<figcaption>Reload configuration validates and applies the full folder. Settings returns to the merged read-only preview. Select the image to open it at full size.</figcaption>
</figure>

## Create another file

Choose **New file**, provide a relative `.yaml` path and enter a configuration
mapping. **Validate new file** checks the entire proposed merge. **Create file**
writes it without overwriting an existing path; reload afterward to apply it.
The empty mapping shown below is a harmless starting point; replace it with your
actual definitions before creating a useful feature, page or check.

<figure class="docs-screenshot" markdown="1">

[![New configuration file form with relative path 30-notes.yaml, an empty YAML mapping, Validate new file and Create file buttons.](../assets/screenshots/config-new-file.png){ loading=lazy }](../assets/screenshots/config-new-file.png)

<figcaption>New file operates on the configuration folder. Cancel exits without creating a file. Select the image to open it at full size.</figcaption>
</figure>

## Test all targets

Choose **Test all connections** to see a separate Passed/Failed result for every
target in the displayed configuration. Testing does not save or apply changes.

<figure class="docs-screenshot" markdown="1">

[![Settings connection test results with Training API, Staging API and Training copy all passing.](../assets/screenshots/config-connections.png){ loading=lazy }](../assets/screenshots/config-connections.png)

<figcaption>Each row includes both the target label and ID, plus the connection result. This capture follows the extra training-copy integration above. Select the image to open it at full size.</figcaption>
</figure>

[Exact merge and save rules](../docs/CONFIG_FOLDERS.md) ·
[Template and form reference](../docs/TEMPLATES_AND_DYNAMIC_FORMS.md)

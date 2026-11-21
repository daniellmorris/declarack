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

[Exact merge and save rules](../docs/CONFIG_FOLDERS.md) ·
[Template and form reference](../docs/TEMPLATES_AND_DYNAMIC_FORMS.md)

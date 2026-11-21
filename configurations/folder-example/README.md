# Configuration folder example

This folder is one merged system configuration. Its paths have an intentional
order: system settings, target definitions, a page, then an override.

- [00-system.yaml](00-system.yaml)
- [10-targets/host.yaml](10-targets/host.yaml)
- [20-pages/engine.yaml](20-pages/engine.yaml)
- [90-overrides.yaml](90-overrides.yaml)

Mappings merge recursively; later lists and scalar values replace earlier ones.
See the [folder guide](../../docs/CONFIG_FOLDERS.md) for mounting, editing, new files
and reload behavior. The [configuration workflow](../../docs/site/guides/configuration-workflow.md)
walks through an editable installation.

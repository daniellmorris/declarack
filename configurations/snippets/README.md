# Configuration snippets

Open **Settings → Example snippets** in Declarack for searchable examples with
copy buttons. The documentation site publishes this same catalog under
**Guides → Configuration snippets**.

Each YAML file is a configuration fragment. `catalog.json` defines its title,
category, description, prerequisite snippet IDs and adaptation notes. Prerequisites
are separate files, including their own prerequisites. Copy them first, then add
the dependent fragment. Use existing definitions instead where appropriate.
Filename prefixes place definitions before overrides; actual deployment files may
need a later name. Mappings merge recursively and lists replace earlier lists.
Replace example target IDs consistently when adapting a snippet to your system.

To contribute an example, add a YAML file and catalog entry. Include placeholders,
required response shapes, mount requirements and whether the example performs
mutations or starts scheduled work. The app bundles these maintained files at
build time; they are not a runtime plugin or an auto-install mechanism. The docs
stager generates its copyable library from the same source. Backend tests compose
every example with its prerequisites and validate the resulting configuration;
no external commands or connections are executed by those tests.

Run `python -m unittest backend.tests.test_configuration_snippets` and the frontend
build after changing snippets. Review the copied fragment through Settings before
saving and reloading it. Do not concatenate fragments with duplicate root keys into
one YAML file; use separate files or merge their mappings explicitly.

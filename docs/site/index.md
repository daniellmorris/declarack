---
hide: [toc, navigation]
---
<div class="docs-hero" markdown>
<p class="eyebrow">Declarack documentation</p>

# Your systems. Your administration interface.

<p class="intro">Connect Docker, Swarm, SSH hosts and HTTP APIs. Define the interface in YAML, map data with JSONata, and reuse the same framework across environments.</p>

<div class="docs-actions" markdown>
[Start in minutes](start/quickstart.md){ .md-button .md-button--primary }
[Build your first interface](tutorials/api-interface.md){ .md-button }
</div>
</div>

[![Current Declarack Fleet dashboard with replica chart and expanded service tasks](assets/screenshots/browser-demo.jpg)](assets/screenshots/browser-demo.jpg)

The browser playground demonstrates nested layouts, formatted metrics and cached
service/task expansion using synthetic infrastructure.

## Choose your path

<div class="docs-cards" markdown>
<div class="docs-card" markdown>
<span class="docs-number">01 / Get running</span>
### Manage Docker and Swarm
Start with the built-in resource views, reviewed actions, container terminals and Compose/stack workflows.

[Open the quickstart →](start/quickstart.md)
</div>
<div class="docs-card" markdown>
<span class="docs-number">02 / Learn by doing</span>
### Build an API interface
Run a small training API, then add tables, detail pages, confirmed actions and dependent dropdowns. No Docker required.

[Follow the tutorial →](tutorials/api-interface.md)
</div>
<div class="docs-card" markdown>
<span class="docs-number">03 / Connect the dots</span>
### Work across targets
Combine independent targets into a dashboard with cards, charts and tables. Keep connection scope explicit.

[Build a multi-target dashboard →](tutorials/dashboard.md)
</div>
<div class="docs-card" markdown>
<span class="docs-number">04 / Go deeper</span>
### Configure the framework
Understand targets, operations, views, pages, checks, templates and adapters, with the current schemas and limits.

[Understand configuration →](start/configuration-model.md)
</div>
</div>

## What Declarack provides

| Capability | Where to learn |
| --- | --- |
| Template-based connection setup | [Add an integration](docs/TEMPLATES_AND_DYNAMIC_FORMS.md) |
| Search, sorting, filters, exports and bulk actions | [Table tools](docs/TABLES_BULK_AND_CHARTS.md) |
| Reusable forms, reviewed changes and tracked plans | [Workflow reference](docs/FRAMEWORK_WORKFLOWS.md) |
| Guided check and notification setup | [Check forms](docs/ENVIRONMENTS_AND_CHECKS.md#guided-check-setup) · [Service forms](docs/NOTIFICATIONS.md#configurable-service-forms) |
| Authenticated AI-assisted configuration | [MCP and shared plugins](docs/AI_PLUGINS.md) |
| Scheduled checks and persisted history | [Checks tutorial](tutorials/checks.md) |
| Two real Swarms, monitoring and SSH tunnels | [Multi-environment lab](examples/multi-environment/README.md) |

See [how Declarack compares with Uptime Kuma, Portainer and other tools](docs/COMPARISON.md)
to choose the right fit.

Declarack is a configurable administration framework with Docker and Swarm as its
most complete integrations. [Notification delivery](docs/NOTIFICATIONS.md) uses Apprise
with persistent retries. It does not claim full Portainer parity, distributed
scheduling, SSO or resource-label policies. Operation-based
roles are supported; see [permissions](docs/AUTHORIZATION.md). See [current coverage](docs/PORTAINER_PARITY.md)
for the exact boundaries.

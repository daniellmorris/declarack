# Choose Declarack for a configurable operations workspace

Declarack brings workload management, API/SSH operations, dashboards, scheduled
checks and failure/recovery notifications into one configuration-defined interface.
Its strongest fit is a homelab or operations workspace where the same person needs
to inspect a problem, understand the service and perform a reviewed change.

For example, define an application-readiness check, notify Slack on failure, follow
the alert back to the check, inspect its Docker/Swarm resources and use the existing
management workflow to restart or update the workload. The operator makes that
change; check failures do not automatically execute remediation actions.

This comparison describes the current repository, reviewed December 10, 2026.
Installed releases can lag these docs. **Built in** means an included workflow;
**configurable** means an author must supply an operation/condition or definition;
**absent** means no first-class implementation. A callable API or SSH command is
not counted as a ready-made monitor, deployment system or security guarantee.

## Where Declarack adds value

- **The interface is part of your configuration.** Reusable views, typed forms,
  dependent choices, confirmation actions, JSONata mappings and multi-target layouts
  can describe your systems without another service-specific React screen.
- **Monitoring has operational context.** Check history and alerts sit alongside
  Compose projects, Swarm services, logs, terminals and reviewed deployment workflows.
- **Setup uses the same building blocks.** Connection templates, check forms and
  notification service forms generate ordinary configuration documents. Adapter or
  installation YAML can add notification forms without changing the frontend.
- **Reviewed configuration has a lifecycle.** Revision/digest checks, saved versus
  active revisions, history-to-draft restore and explicit source publication make
  configuration changes reviewable. Some resource mutations also use Docker versions
  or tracked plans; this is not a universal transaction or rollback guarantee.
- **AI-assisted configuration is included.** Authenticated MCP and Codex/Claude
  packages can help author and review server configuration. Token permissions
  separate saving and activation. Current MCP tools do not operate containers.
- **One controller can be enough.** SQLite and the bundled Apprise library require
  no separate database or notification gateway. PostgreSQL is optional. Swarm
  node-local work uses short-lived jobs instead of worker SSH or a permanent
  Declarack worker daemon; jobs still require compatible nodes and a pullable image.

See [configuration](CONFIGURATION.md), [workflows](FRAMEWORK_WORKFLOWS.md),
[AI setup](AI_PLUGINS.md) and [deployment boundaries](site/guides/deployment.md).

## Monitoring with Uptime Kuma

Uptime Kuma is a focused self-hosted monitor with ready-made protocol checks,
notification integrations, response charts, certificate information and dedicated
status pages. Its [documented features](https://github.com/louislam/uptime-kuma#-features)
make it a strong choice when monitoring is the primary job.

| Need | Declarack today | Uptime Kuma's documented strengths |
| --- | --- | --- |
| HTTP/application readiness | Built-in successful-GET and JSON probes; configurable JSONata conditions and custom paths | HTTP, keyword and JSON-query monitors |
| Container/service health | Configurable conditions over compatible Docker/Swarm reads; management UI included | Dedicated Docker container monitor |
| TCP, ping, DNS and protocol catalog | Trusted custom operations where the execution environment supports them; no equivalent guided catalog | Ready-made protocol monitor types |
| Setup and notifications | YAML-defined forms; direct Apprise delivery; five guided service forms plus full URL/file options | Dedicated monitor/provider setup UI |
| Persistent results | Last 100 samples per check, thresholds, operator pause and failure/recovery history | Monitoring-focused charts and uptime reporting |
| Public visibility | Explicitly publish selected dashboards and check status/history | Dedicated status pages and custom domains |
| Maintenance | Manual pause/resume; scheduled windows absent | [Scheduled/recurring maintenance](https://github.com/louislam/uptime-kuma/wiki/Maintenance) |
| Repeated outage alerts | Transition alerts plus bounded delivery retries; periodic reminders absent | [Configurable resend interval](https://github.com/louislam/uptime-kuma/blob/master/server/model/monitor.js) |
| Push/dead-man monitoring | No inbound heartbeat receiver | [Push monitors](https://github.com/louislam/uptime-kuma/blob/master/src/pages/EditMonitor.vue) |
| Investigate and change workloads | Included Compose/Swarm management, resource inspection and configured API/SSH actions | Monitoring is its primary focus |

Declarack can cover many practical homelab health checks without another monitoring
service, especially when the desired signal already exists in Docker or an API.
It does not reproduce Kuma's dedicated monitoring experience. For a service that
needs uptime percentages, certificate-expiry alerts, heartbeat ingestion or
maintenance scheduling, use a dedicated monitor alongside Declarack today.

Checks run with eight bounded workers, never overlap the same check and support
256 checks at 10–86,400-second intervals. Those are implementation limits, not a
load-test claim or an availability SLA. Configure one active controller. Alert
retries are at least once and can duplicate after a crash; delivery retries are
not repeated-outage reminders. See [check limits](ENVIRONMENTS_AND_CHECKS.md)
and [notification guarantees](NOTIFICATIONS.md).

## Container and deployment tools

| Tool | Good fit | Declarack's complementary focus |
| --- | --- | --- |
| [Portainer](https://docs.portainer.io/) | Broad container-platform administration; capabilities and governance vary between CE/BE | Configurable HTTP/SSH interfaces, cross-target pages and check/alert workflows beside Docker/Swarm management |
| [Dockge](https://github.com/louislam/dockge) | A focused Compose-file stack editor and lifecycle manager | A broader operations interface across Compose, Swarm, APIs and hosts |
| [Komodo](https://komo.do/docs/intro) | Server management, image builds, Git-triggered deployments and scheduled procedures; [Swarm supported](https://komo.do/docs/swarm) | Custom administration interfaces and explicitly reviewed operations; automatic GitOps/build pipelines are absent |
| [Swarmpit](https://github.com/swarmpit/swarmpit) | Dedicated Swarm management with API/MCP integration | A reusable framework for additional transports, custom forms and multi-target layouts |

Portainer's Business Edition documents features such as RBAC, registry management
and commercial support. Declarack supports target-scoped operation roles, but
not team/resource ownership, SSO or a comprehensive resource audit system. Read
[the detailed Docker/Swarm coverage](PORTAINER_PARITY.md) before replacing a tool
whose advanced workflow you depend on. Kubernetes, image builds/push, writable
volume-file management and automated deployments are not supplied by Declarack.

## Choose by the work you need to do

Choose Declarack when you want a configurable workspace for operating your systems
and checking their health, with ordinary YAML definitions and reusable form/UI
building blocks. Choose a dedicated monitor for monitoring-specific reporting and
protocol breadth. Choose a deployment automation tool when automatic build/deploy
pipelines are central. These tools can coexist; one controller does not need to
replace every specialist to reduce the number of interfaces you use each day.

This is a capability comparison, not a benchmark, penetration test, feature-parity
percentage or claim of unique AI/configuration support. Competitor links describe
upstream capabilities and may change; consult their version/edition documentation.

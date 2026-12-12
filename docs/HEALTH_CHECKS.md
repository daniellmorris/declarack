# Health checks in Declarack

Declarack displays upstream health data and runs configured scheduled checks with
persisted state/history. [Apprise notifications](NOTIFICATIONS.md) send configured
failure and recovery alerts through named destinations.

## Health information available today

- Docker inspect data exposes configured health checks and their results when the
  engine supplies them. A running container is not automatically healthy.
- Swarm overviews highlight services below desired replicas and report ready nodes.
  Replica convergence and node readiness differ from application readiness.
- Connector tests probe configured connections on demand. A successful probe does
  not prove that every workload or resource operation is healthy.
- The [Prometheus preset](../configurations/prometheus.yaml) displays target health
  and active alerts from an existing Prometheus server. Prometheus owns that data's
  collection, rule evaluation and retention.
- Configured scheduled checks evaluate a connection or eligible read operation,
  with JSONata conditions and consecutive failure/recovery thresholds.

## Persisted checks

Definitions live in system YAML. The [shared database](STORAGE.md) stores current
state, recent results and operator pauses (SQLite by default, or PostgreSQL). The Checks page provides
Create check, Edit check, Run now, Pause, Resume and dedicated history pages.
Guided setup uses configurable workflow forms with typed probe inputs, draft
testing, notification routing and separate review/save/activation. A browser does not need to stay
open for the controller's scheduler to run.

Read [targets, environments and checks](ENVIRONMENTS_AND_CHECKS.md) for the schema,
interval/retention limits and reset behavior, or follow the
[scheduled-check tutorial](site/tutorials/checks.md). A missing sample starts as
unknown; it is not counted as healthy or as an invented numeric zero.

## What remains outside the implementation

The current scheduler is a local single-controller service, not distributed
coordination across replicas. Configure a check's `notify` list for outbound alerts;
checks without routes record local transitions only. Maintenance windows, alert
acknowledgments and uptime percentages remain future work. Public checks can be
exposed through explicit anonymous permissions; configuration stays administrator-only.

Chart refresh does not store history. Use an upstream time-series query for chart
samples, or the existing check history for check-specific results. No general log
ingestion or DuckDB analytics pipeline is implied.

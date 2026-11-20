# Health checks in Declarack

Declarack can already display existing health information. It does not yet run a
persistent, scheduled monitoring/alerting service.

## Available today

- Docker container detail/inspect data exposes configured health checks and their
  results when Docker supplies them. A running container is not automatically healthy.
- Swarm overviews highlight services below desired replicas and report ready nodes.
  Replica convergence and node readiness are different from application health.
- Settings can test configured connections on demand. Environment summary success
  means its requests completed, not that all workloads are healthy.
- The [Prometheus configuration](../configurations/prometheus.yaml) displays target
  health and active alerts from an existing Prometheus server. Prometheus performs
  the checks, rule evaluation, and retention.
- Custom HTTP/SSH operations can return health JSON for a configured view. The HTTP
  adapter expects a supported response body; it is not a generic HTTP/TCP probe
  engine with status-code assertions, retries, or latency measurements.

## What needs storage?

A single on-demand check can run and display its current result in memory. Reading
Docker's latest health status also does not require Declarack's own health database.
Persistent storage becomes useful for:

- Results surviving a restart.
- Check history and uptime percentages over a defined time window.
- Tracking incidents and consecutive failures/recoveries.
- Notification delivery, retries, and duplicate suppression.
- Scheduled-check state, ownership, and coordination across replicas.

Scheduling itself can run in memory, but reliable scheduling and alerting need
clear restart behavior. A missing sample should be **unknown**, not counted as healthy.

## Suggested implementation direction — not implemented config

Keep check definitions separate from display definitions. An adapter could register
HTTP, TCP, Docker-health, or command check types and return a common result:
`check_id`, `target_id`, `checked_at`, `status`, `duration_ms`, and `message`.
Use explicit timeouts, bounded concurrency, and distinct healthy/unhealthy/unknown states.

For a small single-instance installation, SQLite would be a reasonable initial
store for check results, incident transitions, and retention bookkeeping. DuckDB
could later analyze exported history; it need not own operational alert state.
Multi-replica scheduling would need ownership/locking and storage designed for that
layout rather than several containers independently writing one SQLite file.

The UI could consume current check results through the same operation/feature/
JSONata contracts as the supplied monitoring presets. Current-state dashboards can
therefore precede a built-in scheduler and history store.

There is no `healthchecks:` system-config section or notification engine today.
Any future schema needs an implemented executor and lifecycle design before it is
presented as supported configuration. Existing Docker application `healthcheck:`
definitions remain part of that application's Compose file.

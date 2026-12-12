"""Configuration-driven checks and bounded, persistent monitoring state."""

import hashlib
import json
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

import jsonata
from sqlalchemy import delete, insert, select, update

from backend.configuration_types import mapping, named
from backend.errors import ConfigError, OperationError
from backend.input_schema import arguments
from backend.ssh_transport import isolated_tunnels
from backend.storage import get_storage
from backend.storage.schema import check_history, checks


def eligible_operations(dashboard, target):
    """One eligibility contract for setup catalogs and the scheduler."""
    reads = {
        op for feature in dashboard.views.values() for op in (
            feature["operation"], feature.get("selector", {}).get("operation"),
            feature.get("details", {}).get("operation"))
    }
    provider = dashboard.targets[target][2]
    return {
        key: operation for key, operation in dashboard.operations.items()
        if (binding := operation["bindings"].get(provider))
        and (key in reads or operation.get("check_safe") is True)
        and binding.get("method", "GET").upper() in ("GET", "HEAD")
    }


def definitions(config, dashboard):
    result = {}
    raw = mapping(config.get("checks", {}), "checks")
    if len(raw) > 256:
        raise ConfigError("Configure at most 256 checks.")
    for key, value in raw.items():
        named(key, "checks")
        value = mapping(value, key)
        if set(value) - {
            "title",
            "target",
            "operation",
            "inputs",
            "every",
            "healthy",
            "failure_threshold",
            "recovery_threshold",
            "enabled",
            "notify",
            "notification_template",
        }:
            raise ConfigError(f"{key}: unsupported check setting.")
        target = value.get("target")
        if not isinstance(target, str) or target not in dashboard.targets:
            raise ConfigError(f"{key}: unknown check target.")
        operation = value.get("operation")
        binding = None
        if operation is not None:
            if not isinstance(operation, str) or operation not in dashboard.operations:
                raise ConfigError(f"{key}: unknown check operation.")
            definition = dashboard.operations[operation]
            binding = definition["bindings"].get(dashboard.targets[target][2])
            if operation not in eligible_operations(dashboard, target):
                raise ConfigError(
                    f"{key}: checks require a compatible read operation (or explicit check_safe: true) using GET/HEAD."
                )
        elif value.get("inputs") or "healthy" in value:
            raise ConfigError(
                f"{key}: inputs/healthy require an operation; omit them for a connection check."
            )
        every = value.get("every", 60)
        if isinstance(every, str) and every.endswith(("s", "m", "h")):
            try:
                every = int(every[:-1]) * {"s": 1, "m": 60, "h": 3600}[every[-1]]
            except ValueError:
                every = None
        if type(every) is not int or not 10 <= every <= 86400:
            raise ConfigError(
                f"{key}: every must be 10–86400 seconds, or an s/m/h duration."
            )
        for field in ("failure_threshold", "recovery_threshold"):
            if (
                type(value.get(field, 1)) is not int
                or not 1 <= value.get(field, 1) <= 100
            ):
                raise ConfigError(f"{key}: {field} must be 1–100.")
        if type(value.get("enabled", True)) is not bool:
            raise ConfigError(f"{key}: enabled must be boolean.")
        title = value.get("title", key)
        if not isinstance(title, str) or not title.strip():
            raise ConfigError(f"{key}: title must be text.")
        condition = value.get("healthy", "true")
        if not isinstance(condition, str) or not condition or len(condition) > 4096:
            raise ConfigError(
                f"{key}: healthy must be a JSONata expression under 4096 characters."
            )
        try:
            jsonata.Jsonata(condition, timeout=1000, stack=100, sequence=10000)
            inputs = arguments(
                binding.get("inputs", {}) if binding else {}, value.get("inputs", {})
            )
        except Exception as error:
            raise ConfigError(f"{key}: {error}") from error
        destinations = value.get("notify", [])
        if (
            not isinstance(destinations, list)
            or len(destinations) > 32
            or any(not isinstance(item, str) or item not in dashboard.notifications for item in destinations)
            or len(set(destinations)) != len(destinations)
        ):
            raise ConfigError(f"{key}: notify must list unique configured notification destinations (at most 32).")
        from backend.notification_templates import template
        notification_template = template(value.get("notification_template", {}), key + ".notification_template")
        normalized = {
            "notify": destinations,
            "notification_template": notification_template,
            "id": key,
            "title": title,
            "target": target,
            "operation": operation,
            "inputs": inputs,
            "healthy": condition,
            "every": every,
            "enabled": value.get("enabled", True),
            "failure_threshold": value.get("failure_threshold", 1),
            "recovery_threshold": value.get("recovery_threshold", 1),
        }
        normalized["revision"] = hashlib.sha256(
            json.dumps(
                [{k: v for k, v in normalized.items() if k not in ("notify", "notification_template")},
                 dashboard.targets[target][0], binding], sort_keys=True
            ).encode()
        ).hexdigest()
        result[key] = normalized
    return result


def probe(dashboard, value):
    """Execute one validated probe without changing history, schedules or alerts."""
    with isolated_tunnels():
        if value["operation"] is None:
            dashboard.probe(value["target"])
            ok = True
        else:
            _, target, provider, _ = dashboard.targets[value["target"]]
            binding = dashboard.operations[value["operation"]]["bindings"][
                provider
            ]
            data = dashboard.registry.executors[binding["executor"]].execute(
                target, binding, value["inputs"]
            )
            outcome = jsonata.Jsonata(
                value["healthy"], timeout=1000, stack=100, sequence=10000
            ).evaluate(data)
            if type(outcome) is not bool:
                raise OperationError(
                    "The healthy expression must return true or false."
                )
            ok = outcome
    return ok


class CheckEngine:
    def __init__(self, directory, dashboard, max_workers=8, notifications=None):
        if type(max_workers) is not int or max_workers < 1:
            raise ValueError("Check worker count must be a positive integer.")
        self.notifications = notifications
        self.storage = get_storage(directory)
        self.directory = self.storage.directory
        self.dashboard = dashboard
        self.lock = threading.Lock()
        self.idle = threading.Condition(self.lock)
        self.max_workers = max_workers
        self.running = set()
        self.stop = threading.Event()
        self.thread = None

    def db(self):
        return self.storage.transaction()

    def sync(self, db, definitions):
        db.execute(delete(checks).where(checks.c.id.not_in(list(definitions))))
        existing = {
            row.id: row.revision
            for row in db.execute(select(checks.c.id, checks.c.revision))
        }
        for key, value in definitions.items():
            if key not in existing:
                db.execute(
                    insert(checks).values(
                        id=key,
                        revision=value["revision"],
                        state="unknown",
                        message="Not checked yet.",
                    )
                )
            elif existing[key] != value["revision"]:
                db.execute(
                    update(checks)
                    .where(checks.c.id == key, checks.c.revision != value["revision"])
                    .values(
                        revision=value["revision"],
                        state="unknown",
                        failures=0,
                        successes=0,
                        checked=None,
                        last_success=None,
                        next_run=0,
                        message="Configuration changed; awaiting a new check.",
                    )
                )

    def status(self, check_id=None):
        definitions = self.dashboard().checks
        if check_id is not None and check_id not in definitions:
            raise OperationError("Unknown check.", 404)
        with self.lock, self.db() as db:
            self.sync(db, definitions)
            states = {
                row["id"]: dict(row) for row in db.execute(select(checks)).mappings()
            }
            result = [
                {
                    **value,
                    **states[key],
                    "state": "paused"
                    if states[key]["paused"] or not value["enabled"]
                    else states[key]["state"],
                }
                for key, value in definitions.items()
            ]
            if check_id is None:
                return {"checks": result}
            return {
                "check": next(item for item in result if item["id"] == check_id),
                "history": [
                    dict(row)
                    for row in db.execute(
                        select(check_history)
                        .where(check_history.c.id == check_id)
                        .order_by(check_history.c.sequence.desc())
                        .limit(100)
                    ).mappings()
                ],
            }

    def pause(self, key, paused):
        self.status(key)
        with self.lock, self.db() as db:
            db.execute(
                update(checks)
                .where(checks.c.id == key)
                .values(paused=int(paused), next_run=0)
            )
        return self.status(key)

    def run(self, key, scheduled=False):
        with self.lock:
            if key not in self.dashboard().checks:
                raise OperationError("Unknown check.", 404)
            if key in self.running or len(self.running) >= self.max_workers:
                if scheduled:
                    return
                raise OperationError(
                    "This check is already running or all check workers are busy. Try again shortly.",
                    409,
                )
            if self.stop.is_set():
                if scheduled:
                    return
                raise OperationError("Checks are shutting down.", 409)
            self.running.add(key)
        try:
            self._run(key, scheduled)
        finally:
            with self.idle:
                self.running.remove(key)
                self.idle.notify_all()

    def _run(self, key, scheduled):
        with self.lock:
            dashboard = self.dashboard()
            value = dashboard.checks.get(key)
            if value is None:
                raise OperationError("Unknown check.", 404)
            with self.db() as db:
                self.sync(db, dashboard.checks)
                row = dict(
                    db.execute(select(checks).where(checks.c.id == key))
                    .mappings()
                    .one()
                )
            if row["paused"] or not value["enabled"]:
                raise OperationError("Resume this check before running it.", 409)
            if scheduled and row["next_run"] > time.time():
                return
        started = time.time()
        try:
            ok = probe(dashboard, value)
            message = "Check passed." if ok else "Health condition returned false."
        except Exception as error:
            ok, message = False, str(error) or "Check failed."
        with self.lock:
            # A reload may remove or change a check while its operation is in flight.
            current = self.dashboard().checks.get(key)
            if current is None or current["revision"] != value["revision"]:
                return
            checked = time.time()
            failures, successes = (
                (0, row["successes"] + 1) if ok else (row["failures"] + 1, 0)
            )
            state = row["state"]
            if ok and successes >= value["recovery_threshold"]:
                state = "healthy"
            if not ok and failures >= value["failure_threshold"]:
                state = "failing"
            transition = state != row["state"]
            transaction = self.notifications.transaction if self.notifications else self.db
            with transaction() as db:
                db.execute(
                    update(checks)
                    .where(checks.c.id == key)
                    .values(
                        state=state,
                        failures=failures,
                        successes=successes,
                        checked=checked,
                        last_success=checked if ok else row["last_success"],
                        next_run=checked + value["every"],
                        message=message[:2000],
                    )
                )
                db.execute(
                    insert(check_history).values(
                        id=key,
                        checked=checked,
                        ok=int(ok),
                        state=state,
                        transition=int(transition),
                        message=message[:2000],
                        duration_ms=round((checked - started) * 1000),
                    )
                )
                if (
                    self.notifications and transition
                    and not db.execute(select(checks.c.paused).where(checks.c.id == key)).scalar_one()
                    and (state == "failing" or row["state"] == "failing")
                ):
                    # Commit the alert with the threshold transition, without network I/O.
                    self.notifications.enqueue_transition(db, current, state, checked,
                                                          round((checked - started) * 1000), failures, successes)
                retained = (
                    select(check_history.c.sequence)
                    .where(check_history.c.id == key)
                    .order_by(check_history.c.sequence.desc())
                    .limit(100)
                )
                db.execute(
                    delete(check_history).where(
                        check_history.c.id == key,
                        check_history.c.sequence.not_in(retained),
                    )
                )
                db.execute(
                    delete(check_history).where(
                        check_history.c.sequence.not_in(
                            select(check_history.c.sequence)
                            .order_by(check_history.c.sequence.desc())
                            .limit(25600)
                        )
                    )
                )

    def start(self):
        if self.thread is not None:
            return

        def loop():
            # One scheduler per shared data directory. Do not duplicate alerts/check runs.
            import fcntl

            self.directory.mkdir(parents=True, exist_ok=True)
            # Drain workers before releasing the scheduler lease on shutdown.
            with (self.directory / "checks.lock").open("a") as lease:
                with ThreadPoolExecutor(
                    max_workers=self.max_workers, thread_name_prefix="declarack-check"
                ) as executor:
                    pending = {}
                    while not self.stop.is_set():
                        try:
                            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                            for key, future in list(pending.items()):
                                if future.done():
                                    del pending[key]
                                    try:
                                        future.result()
                                    except OperationError:
                                        pass
                                    except Exception:
                                        import logging

                                        logging.exception(
                                            "Scheduled check execution failed: %s", key
                                        )
                            now = time.time()
                            for value in self.status()["checks"]:
                                key = value["id"]
                                if len(pending) >= self.max_workers:
                                    break
                                if (
                                    value["enabled"]
                                    and not value["paused"]
                                    and value["next_run"] <= now
                                    and key not in pending
                                ):
                                    with self.lock:
                                        busy = key in self.running
                                        full = len(self.running) >= self.max_workers
                                    if full:
                                        break
                                    if not busy:
                                        pending[key] = executor.submit(
                                            self.run, key, scheduled=True
                                        )
                        except BlockingIOError:
                            pass
                        except Exception:
                            import logging

                            logging.exception("Scheduled check dispatch failed")
                        if pending:
                            wait(
                                tuple(pending.values()),
                                timeout=1,
                                return_when=FIRST_COMPLETED,
                            )
                        else:
                            self.stop.wait(1)
                    for future in pending.values():
                        future.cancel()
                with self.idle:
                    self.idle.wait_for(lambda: not self.running)

        self.thread = threading.Thread(
            target=loop, name="declarack-checks", daemon=True
        )
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join()
        with self.idle:
            self.idle.wait_for(lambda: not self.running)

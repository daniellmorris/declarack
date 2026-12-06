"""Notification configuration, transactional outbox and independent bounded delivery."""

import hashlib
import json
import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from sqlalchemy import delete, func, insert, select, text, update

from backend.configuration_types import absolute, mapping, named
from backend.credentials import read_secret
from backend.errors import ConfigError, OperationError
from backend.storage import get_storage
from backend.storage.schema import notifications

PENDING_LIMIT = 1024
HISTORY_LIMIT = 1000
MAX_ATTEMPTS = 5


def definitions(config, registry):
    raw = mapping(config.get("notifications", {}), "notifications")
    if len(raw) > 128:
        raise ConfigError("Configure at most 128 notification destinations.")
    result = {}
    for key, value in raw.items():
        named(key, "notifications")
        value = mapping(value, key)
        if set(value) - {"label", "provider", "url", "enabled"}:
            raise ConfigError(f"{key}: unsupported notification setting.")
        provider = value.get("provider", "apprise")
        if (
            not isinstance(provider, str)
            or provider not in registry.notification_providers
        ):
            raise ConfigError(f"{key}: unknown notification provider.")
        label = value.get("label", key)
        if not isinstance(label, str) or not label.strip() or len(label) > 120:
            raise ConfigError(f"{key}: label must be text under 120 characters.")
        if type(value.get("enabled", True)) is not bool:
            raise ConfigError(f"{key}: enabled must be boolean.")
        secret = mapping(value.get("url"), key + ".url")
        if set(secret) == {"file"}:
            absolute(secret["file"], key + ".url")
        elif set(secret) == {"value"}:
            registry.notification_providers[provider].validate(secret["value"])
        else:
            raise ConfigError(f"{key}: URL requires exactly one file or value.")
        normalized = {
            "label": label,
            "provider": provider,
            "url": secret,
            "enabled": value.get("enabled", True),
        }
        normalized["revision"] = hashlib.sha256(
            json.dumps(normalized, sort_keys=True).encode()
        ).hexdigest()
        result[key] = normalized
    return result


class NotificationEngine:
    def __init__(self, directory, dashboard):
        self.storage = get_storage(directory)
        self.dashboard = dashboard
        self.stop = threading.Event()
        self.thread = None

    @contextmanager
    def transaction(self):
        with self.storage.transaction() as db:
            if db.dialect.name == "postgresql":
                db.execute(text("SELECT pg_advisory_xact_lock(1726194731)"))
            yield db

    def prune(self, db):
        retained = (
            select(notifications.c.id)
            .where(notifications.c.status.in_(["sent", "failed", "cancelled"]))
            .order_by(notifications.c.created.desc(), notifications.c.id)
            .limit(HISTORY_LIMIT)
        )
        db.execute(
            delete(notifications).where(
                notifications.c.status.in_(["sent", "failed", "cancelled"]),
                notifications.c.id.not_in(retained),
            )
        )

    def enqueue(
        self,
        db,
        destination,
        event,
        title,
        body,
        check_id=None,
        event_id=None,
        snapshot=None,
    ):
        definition = (
            snapshot if snapshot is not None else self.dashboard()
        ).notifications.get(destination)
        if not definition or not definition["enabled"]:
            return None
        identifier = event_id or uuid.uuid4().hex
        if db.execute(
            select(notifications.c.id).where(notifications.c.id == identifier)
        ).first():
            return identifier
        count = db.execute(
            select(func.count())
            .select_from(notifications)
            .where(notifications.c.status.in_(["pending", "sending"]))
        ).scalar_one()
        if count >= PENDING_LIMIT and check_id is None:
            raise OperationError(
                "Notification queue is full. Retry after deliveries finish.", 409
            )
        db.execute(
            insert(notifications).values(
                id=identifier,
                destination=destination,
                revision=definition["revision"],
                check_id=check_id,
                event=event,
                title=title[:240],
                body=body[:4000],
                status="failed" if count >= PENDING_LIMIT else "pending",
                attempts=0,
                created=time.time(),
                next_run=0,
                finished=time.time() if count >= PENDING_LIMIT else None,
                message="Queue full; alert was not delivered."
                if count >= PENDING_LIMIT
                else "Queued.",
            )
        )
        self.prune(db)
        return identifier

    def enqueue_transition(
        self, db, check, state, checked, duration_ms=0, failures=0, successes=0
    ):
        from backend.notification_templates import DEFAULTS, context, render

        dashboard = self.dashboard()
        current = dashboard.checks.get(check["id"])
        if current is None or current["revision"] != check["revision"]:
            return
        check = current
        selected = getattr(dashboard, "notification_defaults", DEFAULTS)
        target = (
            dashboard.targets.get(check["target"])
            if hasattr(dashboard, "targets")
            else None
        )
        values = context(
            check,
            state,
            checked,
            duration_ms,
            failures,
            successes,
            selected["base_url"],
            target[0].get("label") if target else None,
        )
        message = render(selected, check.get("notification_template", {}), values)
        for destination in check.get("notify", []):
            identifier = hashlib.sha256(
                json.dumps(
                    [check["id"], check["revision"], checked, state, destination]
                ).encode()
            ).hexdigest()
            self.enqueue(
                db,
                destination,
                state,
                message["title"],
                message["body"],
                check["id"],
                identifier,
                snapshot=dashboard,
            )

    def test(self, destination):
        if destination not in self.dashboard().notifications:
            raise OperationError("Unknown active notification destination.", 404)
        with self.transaction() as db:
            identifier = self.enqueue(
                db,
                destination,
                "test",
                "Declarack test notification",
                "Your Declarack notification destination is working.",
            )
        if identifier is None:
            raise OperationError(
                "Enable and activate this destination before testing.", 409
            )
        return {
            "id": identifier,
            "message": "Test queued. See delivery history for its result.",
        }

    def status(self):
        with self.storage.engine.connect() as db:
            rows = (
                db.execute(
                    select(notifications)
                    .order_by(notifications.c.created.desc(), notifications.c.id)
                    .limit(100)
                )
                .mappings()
                .all()
            )
        return {
            "destinations": [
                {"id": key, "label": value["label"], "enabled": value["enabled"]}
                for key, value in self.dashboard().notifications.items()
            ],
            "deliveries": [dict(row) for row in rows],
        }

    def claim(self):
        with self.transaction() as db:
            row = (
                db.execute(
                    select(notifications)
                    .where(
                        notifications.c.status.in_(["pending", "sending"]),
                        notifications.c.next_run <= time.time(),
                    )
                    .order_by(notifications.c.created, notifications.c.id)
                    .limit(1)
                    .with_for_update()
                )
                .mappings()
                .first()
            )
            if not row:
                return None
            row = dict(row)
            if row["attempts"] >= MAX_ATTEMPTS:
                db.execute(
                    update(notifications)
                    .where(notifications.c.id == row["id"])
                    .values(
                        status="failed",
                        finished=time.time(),
                        message="Interrupted delivery exhausted its attempts; upstream outcome may be unknown.",
                    )
                )
                self.prune(db)
                return None
            row["attempts"] += 1
            db.execute(
                update(notifications)
                .where(notifications.c.id == row["id"])
                .values(
                    status="sending",
                    attempts=row["attempts"],
                    message="Delivering.",
                    next_run=time.time() + 90,
                )
            )
            return row

    def deliver(self, row):
        dashboard = self.dashboard()
        definition = dashboard.notifications.get(row["destination"])
        status, message = (
            "cancelled",
            "Destination or check routing removed, disabled or changed.",
        )
        routing = row["check_id"] is None or row["destination"] in dashboard.checks.get(
            row["check_id"], {}
        ).get("notify", [])
        if (
            routing
            and definition
            and definition["enabled"]
            and definition["revision"] == row["revision"]
        ):
            try:
                success = dashboard.registry.notification_providers[
                    definition["provider"]
                ].send(
                    read_secret(definition["url"]),
                    row["title"],
                    row["body"],
                    row["event"],
                )
            except Exception:
                # Never persist exceptions: upstream errors may contain credentials.
                success = False
            status = (
                "sent"
                if success
                else "failed"
                if row["attempts"] >= MAX_ATTEMPTS
                else "pending"
            )
            message = (
                "Delivered."
                if success
                else "Delivery failed. Check credentials and provider connectivity."
            )
        now = time.time()
        with self.transaction() as db:
            db.execute(
                update(notifications)
                .where(
                    notifications.c.id == row["id"],
                    notifications.c.status == "sending",
                    notifications.c.attempts == row["attempts"],
                )
                .values(
                    status=status,
                    message=message,
                    finished=None if status == "pending" else now,
                    next_run=now + min(3600, 30 * 2 ** (row["attempts"] - 1)),
                )
            )
            self.prune(db)

    def start(self):
        if self.thread is not None:
            return

        def loop():
            import fcntl

            self.storage.directory.mkdir(parents=True, exist_ok=True)
            with (self.storage.directory / "notifications.lock").open("a") as lease:
                while not self.stop.is_set():
                    try:
                        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        self.stop.wait(1)
                if self.stop.is_set():
                    return
                # A crash may occur after a provider accepted a message. At-least-once delivery.
                with self.transaction() as db:
                    db.execute(
                        update(notifications)
                        .where(notifications.c.status == "sending")
                        .values(
                            status="pending",
                            next_run=0,
                            message="Interrupted delivery; queued again.",
                        )
                    )
                with ThreadPoolExecutor(
                    max_workers=4, thread_name_prefix="declarack-notify"
                ) as pool:
                    pending = set()
                    while not self.stop.is_set():
                        try:
                            for future in tuple(pending):
                                if future.done():
                                    pending.remove(future)
                                    future.result()
                            while len(pending) < 4 and not self.stop.is_set():
                                row = self.claim()
                                if row is None:
                                    break
                                pending.add(pool.submit(self.deliver, row))
                        except Exception:
                            logging.exception("Notification worker failed.")
                        self.stop.wait(0.5)

        self.thread = threading.Thread(
            target=loop, name="declarack-notifications", daemon=True
        )
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join()

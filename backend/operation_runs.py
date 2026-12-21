"""Server-owned step execution with explicit recovery and durable run records."""

import fcntl
import hashlib
import json
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass
from uuid import uuid4

from sqlalchemy import delete, insert, select, update

from backend.errors import OperationError
from backend.identity import current_actor
from backend.storage import get_storage
from backend.storage.schema import runs

TERMINAL = {"completed", "failed", "interrupted"}


@dataclass
class Step:
    id: str
    title: str
    execute: object
    when: object = None
    retry_safe: bool = False


class RunStore:
    def __init__(self, directory, *, storage=None):
        self.storage = storage if storage is not None else get_storage(directory)
        self.directory = self.storage.directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.locks = self.directory / "operation-locks"
        self.locks.mkdir(exist_ok=True)
        self.threads = {}
        self.thread_lock = threading.Lock()

    def db(self):
        return self.storage.transaction()

    def file_lock(self, name):
        handle = (self.locks / name).open("a")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.close()
            raise OperationError(
                "Another operation is already running for this resource.", 409
            )
        return handle

    @staticmethod
    def rows(steps):
        return [
            {
                "id": step.id,
                "title": step.title,
                "retry_safe": step.retry_safe,
                "status": "pending",
            }
            for step in steps
        ]

    @staticmethod
    def bounded(value):
        try:
            text = json.dumps(value, allow_nan=False)
            return (
                text
                if len(text.encode()) <= 128 * 1024
                else json.dumps({"truncated": True})
            )
        except (TypeError, ValueError):
            return json.dumps({"unavailable": "Result could not be serialized."})

    def start(
        self,
        *,
        target,
        resource,
        steps,
        recovery=(),
        context=None,
        metadata=None,
        result=None,
        execution_context=None,
        continue_on_error=False,
        run_id=None,
    ):
        if current_actor.get() and current_actor.get().get('role') != 'admin':
            raise OperationError('Background execution requires Administrator access.', 403)
        identifiers = [step.id for step in steps]
        if not steps or len(identifiers) != len(set(identifiers)):
            raise OperationError("A plan needs uniquely named steps.")
        if run_id is not None and (not isinstance(run_id, str) or len(run_id) != 32 or any(c not in "0123456789abcdef" for c in run_id)):
            raise OperationError("Invalid operation run ID.")
        resource_lock = self.file_lock(
            "resource-" + hashlib.sha256(resource.encode()).hexdigest()
        )
        run_id = run_id or uuid4().hex
        run_lock = None
        try:
            run_lock = self.file_lock("run-" + run_id)
            ctx = dict(context or {})
            ctx["run_id"] = run_id
            state = {"steps": self.rows(steps), "recovery": self.rows(recovery)}
            with self.db() as db:
                db.execute(
                    insert(runs).values(
                        id=run_id,
                        target=target,
                        resource=resource,
                        status="running",
                        started=time.time(),
                        metadata=json.dumps({**(metadata or {}), "actor": current_actor.get() or {"type": "system"}}),
                        steps=json.dumps(state["steps"]),
                        recovery=json.dumps(state["recovery"]),
                        result="null",
                    )
                )
                db.execute(
                    delete(runs).where(
                        runs.c.status.in_(TERMINAL),
                        runs.c.id.not_in(
                            select(runs.c.id)
                            .order_by(runs.c.started.desc())
                            .limit(1000)
                        ),
                    )
                )

            def worker():
                error = None
                status = "completed"
                try:
                    with execution_context() if execution_context else nullcontext():
                        try:
                            self.execute_steps(
                                run_id,
                                steps,
                                ctx,
                                state,
                                "steps",
                                continue_on_error=continue_on_error,
                            )
                            failed = sum(
                                row["status"] == "failed" for row in state["steps"]
                            )
                            if failed:
                                raise OperationError(
                                    f"{failed} resource operation(s) failed. Review individual results before retrying."
                                )
                        except Exception as failure:
                            error = str(failure) or type(failure).__name__
                            status = "failed"
                            try:
                                self.save(run_id, status="recovering", error=error)
                            except Exception as journal_failure:
                                error += "; journal update failed: " + str(
                                    journal_failure
                                )
                            self.execute_steps(
                                run_id,
                                recovery,
                                ctx,
                                state,
                                "recovery",
                                best_effort=True,
                            )
                    summary = result(ctx) if result else None
                    self.save(
                        run_id,
                        status=status,
                        finished=time.time(),
                        result=self.bounded(summary),
                        error=error,
                    )
                except Exception as failure:
                    self.save(
                        run_id,
                        status="failed",
                        finished=time.time(),
                        error=error or str(failure),
                    )
                finally:
                    run_lock.close()
                    resource_lock.close()
                    (self.locks / ("run-" + run_id)).unlink(missing_ok=True)
                    with self.thread_lock:
                        self.threads.pop(run_id, None)

            thread = threading.Thread(
                target=worker, name="declarack-operation-" + run_id[:8], daemon=True
            )
            with self.thread_lock:
                self.threads[run_id] = thread
            thread.start()
            return {"run_id": run_id, "status": "running"}
        except Exception:
            if run_lock:
                run_lock.close()
            resource_lock.close()
            raise

    def save(self, run_id, **values):
        with self.db() as db:
            db.execute(update(runs).where(runs.c.id == run_id).values(**values))

    def execute_steps(
        self, run_id, steps, ctx, state, key, best_effort=False, continue_on_error=False
    ):
        def persist():
            try:
                self.save(run_id, **{key: json.dumps(state[key])})
            except Exception:
                if not best_effort:
                    raise

        for index, step in enumerate(steps):
            row = state[key][index]
            # Normal execution must journal before a side effect. Recovery safety
            # actions still run if the journal itself is unavailable.
            row.update(status="running", started=time.time())
            persist()
            try:
                if step.when and not step.when(ctx):
                    row["status"] = "skipped"
                    continue
                value = step.execute(ctx)
                row.update(
                    status="completed",
                    finished=time.time(),
                    result=json.loads(self.bounded(value)),
                )
                ctx[step.id] = value
            except Exception as failure:
                row.update(
                    status="failed",
                    finished=time.time(),
                    error=str(failure) or type(failure).__name__,
                )
                if not (best_effort or continue_on_error):
                    raise
            finally:
                persist()

    def record(self, row):
        result = dict(row)
        for key in ("metadata", "steps", "recovery", "result"):
            result[key] = json.loads(result[key])
        if result["status"] in ("running", "recovering"):
            try:
                handle = self.file_lock("run-" + result["id"])
            except OperationError:
                return result
            else:
                handle.close()
                with self.db() as db:
                    db.execute(
                        update(runs)
                        .where(
                            runs.c.id == result["id"],
                            runs.c.status.in_(["running", "recovering"]),
                        )
                        .values(
                            status="interrupted",
                            finished=time.time(),
                            error="Backend stopped during execution; inspect resources before recovery or retry.",
                        )
                    )
                    latest = (
                        db.execute(select(runs).where(runs.c.id == result["id"]))
                        .mappings()
                        .first()
                    )
                result = dict(latest)
                for key in ("metadata", "steps", "recovery", "result"):
                    result[key] = json.loads(result[key])
        if result["status"] == "interrupted":
            for key in ("steps", "recovery"):
                for step in result[key]:
                    if step["status"] == "running":
                        step["status"] = "interrupted"
        return result

    def get(self, run_id):
        with self.db() as db:
            row = db.execute(select(runs).where(runs.c.id == run_id)).mappings().first()
        if row is None:
            raise OperationError("Unknown operation run.", 404)
        return self.record(row)

    def list(self):
        with self.db() as db:
            rows = (
                db.execute(select(runs).order_by(runs.c.started.desc()).limit(100))
                .mappings()
                .all()
            )
        return {"runs": [self.record(row) for row in rows]}

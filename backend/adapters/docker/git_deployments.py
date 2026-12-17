"""Poll explicitly tracked Git branches and reuse the deployment adapters."""

import json
import logging
import threading
import time

from backend.errors import OperationError
from backend.identity import current_actor
from backend.operation_runs import Step
from backend.sources.git import branch_head
from backend.ssh_transport import isolated_tunnels
from backend.storage.documents import scope_key

LOG = logging.getLogger(__name__)
RETRY_SECONDS = 300
POLL_SECONDS = 60


def require_tracking_access(source):
    actor = current_actor.get()
    if source.get("auto_deploy") and actor and actor.get("role") != "admin":
        raise OperationError(
            "Enabling automatic deployment requires Administrator access.", 403
        )


def tracking_store(storage, target):
    return storage.documents("docker.git_deployments", scope_key(target))


def tracking_status(storage, target, name, source):
    if not source.get("auto_deploy"):
        return {}
    state = tracking_store(storage, target).get_json(name) or {}
    if state.get("source") != source:
        return {"state": "Waiting for first check"}
    return {
        key: state[key]
        for key in ("state", "commit", "run_id", "checked_at")
        if key in state
    }


class GitDeployments:
    def __init__(self, dashboard, storage, run_store, stacks, compose):
        self.dashboard = dashboard
        self.storage = storage
        self.run_store = run_store
        self.stacks = stacks
        self.compose = compose
        self.stop = threading.Event()
        self.thread = threading.Thread(
            target=self.loop, name="git-deployments", daemon=True
        )

    def start(self):
        self.thread.start()

    def close(self):
        self.stop.set()
        self.thread.join(timeout=2)

    def loop(self):
        while not self.stop.is_set():
            try:
                self.poll()
            except Exception:
                LOG.exception("Git deployment scheduler failed")
            self.stop.wait(POLL_SECONDS)

    def poll(self):
        dashboard = self.dashboard()
        for target_id, (_, target, provider, operations) in dashboard.targets.items():
            if self.stop.is_set():
                return
            if (
                provider == "docker_swarm"
                and {"stacks.preview", "stacks.deploy"} <= operations.keys()
            ):
                kind, namespace = "stacks", "swarm.stacks"
            elif (
                provider == "docker_standalone"
                and {"compose.preview", "compose.up"} <= operations.keys()
            ):
                kind, namespace = "compose", "docker.compose"
            else:
                continue
            sources = self.storage.documents(namespace, scope_key(target))
            status = tracking_store(self.storage, target)
            for row in sources.list():
                value = json.loads(bytes(row["content"]))
                source = value.get("source", {}) if kind == "stacks" else value
                if source.get("type") != "git" or not source.get("auto_deploy"):
                    continue
                # Deployment metadata on Compose records is independent of source authorization.
                source = {
                    key: source[key]
                    for key in (
                        "type",
                        "git_url",
                        "ref",
                        "git_path",
                        "credential",
                        "auto_deploy",
                    )
                }
                try:
                    self.check(
                        dashboard,
                        target_id,
                        target,
                        kind,
                        row["name"],
                        source,
                        value.get("commit"),
                        status,
                    )
                except Exception:
                    LOG.exception(
                        "Git deployment check failed for %s/%s", target_id, row["name"]
                    )

    def check(
        self, dashboard, target_id, target, kind, name, source, deployed_commit, status
    ):
        record = status.get(name)
        previous = json.loads(bytes(record["content"])) if record else {}
        if previous.get("source") != source:
            previous = {}
        now = time.time()
        old_run = previous.get("run_id")
        run = None
        if old_run:
            try:
                run = self.run_store().get(old_run)
            except OperationError as error:
                if error.status != 404:
                    raise
            if run and run["status"] in ("running", "recovering"):
                return
        try:
            commit = branch_head(source, target.get("git_credentials", {}))
        except OperationError:
            self.record(
                status,
                name,
                record,
                {
                    "source": source,
                    "state": "Could not check the branch",
                    "checked_at": now,
                    **(
                        {"attempt": previous["attempt"]}
                        if "attempt" in previous
                        else {}
                    ),
                },
            )
            return
        if commit == deployed_commit:
            self.record(
                status,
                name,
                record,
                {
                    "source": source,
                    "state": "Up to date",
                    "commit": commit,
                    "checked_at": now,
                    **({"run_id": old_run} if old_run else {}),
                },
            )
            return
        attempt = previous.get("attempt") or {}
        if (
            attempt.get("commit") == commit
            and now - attempt["started_at"] < RETRY_SECONDS
        ):
            if run and run["status"] in ("failed", "interrupted"):
                self.record(
                    status,
                    name,
                    record,
                    {
                        **previous,
                        "state": "Deployment failed · retry pending",
                        "checked_at": now,
                    },
                )
            return
        claim = {
            "source": source,
            "state": "Deploying",
            "commit": commit,
            "checked_at": now,
            "attempt": {"commit": commit, "started_at": now},
        }
        if not self.record(status, name, record, claim):
            return

        def deploy(_):
            if dashboard is not self.dashboard():
                raise OperationError(
                    "Active configuration changed before automatic deployment.", 409
                )
            context = self.stacks.context.use_target(target)
            with context:
                if kind == "stacks":
                    return self.stacks.stack_operation(
                        name,
                        "deploy",
                        {"commit": commit, "tracking_source": source},
                        verify=True,
                    )
                return self.compose.execute(
                    target,
                    "tracked_up",
                    {"name": name, "commit": commit, "tracking_source": source},
                )

        try:
            result = self.run_store().start(
                target=target_id,
                resource=f"git:{kind}:{scope_key(target)}:{name}",
                metadata={
                    "operation": "git-deploy",
                    "source_name": name,
                    "commit": commit,
                },
                steps=[Step("deploy", "Deploy the tracked Git commit", deploy)],
                result=lambda context: context["deploy"],
                execution_context=isolated_tunnels,
            )
        except OperationError:
            current = status.get(name)
            self.record(
                status, name, current, {**claim, "state": "Deployment could not start"}
            )
            return
        current = status.get(name)
        self.record(status, name, current, {**claim, "run_id": result["run_id"]})

    @staticmethod
    def record(store, name, row, value):
        try:
            store.put_json(
                name, value, expected_revision=row["revision"] if row else None
            )
            return True
        except OperationError as error:
            if error.status != 409:
                raise
            return False

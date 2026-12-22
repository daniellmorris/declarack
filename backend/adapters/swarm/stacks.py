"""Stack sources, deployment and reviewed volume cleanup."""

import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import yaml
from cryptography.fernet import InvalidToken

from backend.adapters.docker.credentials import docker_config
from backend.adapters.docker.git_deployments import (
    require_tracking_access,
    tracking_status,
)
from backend.adapters.docker.validation import (
    ARCHIVE_MAX,
    COMPOSE_MAX,
    relative,
    text_field,
    valid_name,
    within,
)
from backend.adapters.swarm.source_store import StackSources
from backend.api_support import ApiError
from backend.configuration_types import UniqueKeys
from backend.errors import ConfigError, OperationError
from backend.sources.git import checkout as checkout_git
from backend.sources.git import definition as git_definition
from backend.storage import get_storage


class GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, message, headers, url):
        if (
            urlsplit(url).scheme != "https"
            or urlsplit(url).netloc != "codeload.github.com"
        ):
            raise ApiError("Unexpected GitHub redirect.", 502)
        return Request(url, headers={"User-Agent": "Declarack"})


class StackService:
    def __init__(self, context, client, jobs, storage=None):
        self.context, self.client, self.jobs = context, client, jobs
        self.storage=storage or (lambda:get_storage(self.context.data))
        self.lock = threading.Lock()
        self.deploying = set()

    def source_store(self,directory=None):
        return StackSources(get_storage(directory) if directory is not None else self.storage(),self.context.current_target.get())

    def feature_cipher(self):
        with self.lock:return self.source_store().cipher()

    def init(self,directory=None):
        return self.source_store(directory).cipher()

    def records(self,name=None):
        return self.source_store().records(name)

    def stack_sources(self):
        return {
            "items": [
                {
                    "name": name,
                    **json.loads(source),
                    "deployed": deployed,
                    "commit": sha,
                    "hasToken": bool(has_token),
                    "tracking": tracking_status(self.storage(), self.context.current_target.get(), name, json.loads(source)),
                }
                for name, source, deployed, sha, has_token in self.records()
            ]
        }

    def save_stack(self, name, body=None):
        self.client.manager()
        valid_name(name)
        body = body or {}
        if any(body.get(key) for key in ("token","user")):
            raise ApiError("Use a named Git credential profile instead of per-stack credentials.")
        mode = body.get("type")
        saved_token = None
        if mode == "editor":
            source = {"type": mode, "yaml": text_field(body, "yaml", COMPOSE_MAX)}
        elif mode == "folder":
            folder = text_field(body, "folder")
            relative(folder)
            source = {"type": mode, "folder": folder}
        elif mode == "git":
            settings=self.context.current_target.get() or {}
            source=git_definition(body,settings.get('git_credentials',{}))
        else:
            raise ApiError("Choose a stack source.")
        require_tracking_access(source)
        target = self.context.current_target.get()
        endpoint = (target.get("ssh_tunnel") or target["socket"]) if target else self.context.socket
        with self.lock:
            if (endpoint, name) in self.deploying:
                raise ApiError("Another operation is running for this stack.", 409)
            self.source_store().save(name, source, saved_token)
        return {"ok": True}

    def github_get(self, url, token, limit):
        headers = {"User-Agent": "Declarack", "Accept": "application/vnd.github+json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            with build_opener(GitHubRedirect()).open(
                Request(url, headers=headers), timeout=15
            ) as response:
                data = response.read(limit + 1)
        except HTTPError as exc:
            raise ApiError(
                f"GitHub returned HTTP {exc.code}. Check the repository, tag, and PAT permissions.",
                502,
            ) from exc
        except (OSError, URLError) as exc:
            raise ApiError(
                "Could not fetch the stack source from GitHub.", 502
            ) from exc
        if len(data) > limit:
            raise ApiError("GitHub response exceeded the size limit.")
        return data

    def checkout(self, source, encrypted, target):
        try:
            token = (
                (
                    self.feature_cipher()
                )
                .decrypt(encrypted)
                .decode()
                if encrypted
                else ""
            )
        except InvalidToken as exc:
            raise ApiError("Re-enter the GitHub PAT for this stack.", 409) from exc
        base = f"https://api.github.com/repos/{source['repo']}"
        ref = quote(source["tag"], safe="/")
        metadata = json.loads(
            self.github_get(f"{base}/commits/refs/tags/{ref}", token, 1024 * 1024)
        )
        sha = metadata.get("sha", "")
        if not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise ApiError("GitHub did not return a valid commit.", 502)
        archive = self.github_get(f"{base}/tarball/{sha}", token, ARCHIVE_MAX)
        try:
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r|gz") as tar:
                total = 0
                for index, member in enumerate(tar):
                    total += member.size
                    if total > 64 * 1024 * 1024 or index >= 5000:
                        raise ApiError(
                            "GitHub repository exceeds the extraction limit."
                        )
                    parts = relative(member.name).parts[1:]
                    if not parts or member.isdir():
                        continue
                    if not member.isfile():
                        raise ApiError(
                            "GitHub stack archives must contain regular files and directories."
                        )
                    dest = within(target, Path(*parts))
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with tar.extractfile(member) as stream, dest.open("wb") as output:
                        output.write(stream.read())
        except (tarfile.TarError, OSError) as exc:
            raise ApiError("Could not extract the GitHub stack source.", 502) from exc
        return within(target, relative(source["path"])), sha

    def read_compose(self, path):
        try:
            if not path.is_file():
                raise OSError()
            with path.open("rb") as stream:
                content = stream.read(COMPOSE_MAX + 1)
            if len(content) > COMPOSE_MAX:
                raise ApiError("The Compose file exceeds 512 KiB.")
            return content.decode()
        except (OSError, UnicodeError) as exc:
            raise ApiError(
                "Could not read a UTF-8 Compose file at the selected source."
            ) from exc

    def run_cli(self, args, directory=None, content=None, *, validation_details=False):
        # Pass only the runtime variables Docker needs. Keep dashboard credentials out of interpolation.
        env = {
            "PATH": os.environ["PATH"],
            "DOCKER_HOST": f"unix://{self.client.manager_socket()}",
            "DOCKER_CONFIG": "/etc/declarack/docker",
        }
        settings=self.context.current_target.get() or {}
        with (
            docker_config(settings if args and args[0] == "deploy" else {}) as registry_directory,
            tempfile.TemporaryFile() as output,
            tempfile.TemporaryFile() as diagnostics,
        ):
            env['DOCKER_CONFIG']=registry_directory
            try:
                result = subprocess.run(
                    ["docker", "stack", *args],
                    cwd=directory,
                    env=env,
                    input=content.encode() if content is not None else b"",
                    stdout=output,
                    stderr=diagnostics if validation_details else subprocess.STDOUT,
                    timeout=90,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise ApiError(
                    "Docker CLI timed out. Inspect the stack before retrying.", 504
                ) from exc
            except OSError as exc:
                raise ApiError("Docker CLI is unavailable.", 502) from exc
            output.seek(max(0, output.tell() - 64 * 1024))
            message = output.read().decode(errors="replace").strip()
            if result.returncode and validation_details:
                diagnostics.seek(max(0, diagnostics.tell() - 8192))
                diagnostic = diagnostics.read().decode(errors="replace").strip()
                raise OperationError(
                    "Docker could not validate the stack source."
                    + (f"\n{diagnostic}" if diagnostic else ""),
                    422,
                )
        if result.returncode:
            raise ApiError(
                "Docker CLI rejected the operation. Inspect the output and current stack state.",
                422,
                output=message,
            )
        return message

    def reviewed_volume_names(self, stack, content):
        try:
            compose = yaml.load(content, Loader=UniqueKeys)
        except (yaml.YAMLError, ConfigError) as exc:
            raise ApiError(
                "Could not read named volumes from the reviewed Compose file."
            ) from exc
        definitions = compose.get("volumes", {}) if isinstance(compose, dict) else {}
        if not isinstance(definitions, dict):
            return set()
        names = set()
        for key, definition in definitions.items():
            definition = definition or {}
            if (
                not isinstance(definition, dict)
                or definition.get("external")
                or not isinstance(key, str)
            ):
                continue
            name = f"{stack}_{key}"
            if definition.get("name", name) == name and re.fullmatch(
                r"[a-zA-Z0-9][a-zA-Z0-9_.-]{1,127}", name
            ):
                names.add(name)
        return names

    def stack_volume_job(self, node, stack, operation, values):
        binding = {
            "mount_profile": "docker_socket",
            "output": "agent_json",
            "write": operation.endswith("-remove"),
        }
        command = [
            "python",
            "-m",
            "backend.adapters.docker.node_agent",
            operation,
            json.dumps({"stack": stack, **values}),
        ]
        return self.jobs.worker_operation(
            node,
            None,
            None,
            target=self.context.current_target.get(),
            binding=binding,
            command=command,
        )

    def scan_stack_volumes(self, stack, content, selected_nodes=None):
        names = self.reviewed_volume_names(stack, content)
        if not names:
            return {"items": [], "warnings": []}
        if self.context.demo:
            items = [
                {
                    "node": "n2",
                    "nodeName": "worker-01",
                    "name": name,
                    "created": "demo-volume",
                }
                for name in sorted(names)
                if selected_nodes is None or "n2" in selected_nodes
            ]
            return {"items": items, "warnings": []}
        filters = quote(
            json.dumps({"label": [f"com.docker.stack.namespace={stack}"]}), safe=""
        )
        services = self.client.request("/services?filters=" + filters)
        current_mounts = {
            mount.get("Source")
            for service in services
            for mount in (
                service["Spec"]["TaskTemplate"].get("ContainerSpec") or {}
            ).get("Mounts")
            or []
            if mount.get("Type") == "volume"
        }
        names &= current_mounts
        service_ids = [service["ID"] for service in services]
        if not names:
            return {"items": [], "warnings": []}
        nodes = [
            node
            for node in self.client.request("/nodes")
            if selected_nodes is None or node["ID"] in selected_nodes
        ]

        def collect(node):
            label = node.get("Description", {}).get("Hostname") or node["ID"]
            try:
                result = self.stack_volume_job(
                    node["ID"],
                    stack,
                    "stack-volumes",
                    {"names": sorted(names), "service_ids": service_ids},
                )
                return (
                    [
                        {**item, "node": node["ID"], "nodeName": label}
                        for item in result["items"]
                    ],
                    [f"{label}: {warning}" for warning in result.get("warnings", [])],
                )
            except ApiError as error:
                return [], [f"{label}: {error.message}"]

        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(
                pool.map(
                    lambda pair: pair[0].run(collect, pair[1]),
                    [(copy_context(), node) for node in nodes],
                )
            )
        return {
            "items": [item for items, _ in results for item in items],
            "warnings": [warning for _, warnings in results for warning in warnings],
        }

    def selected_stack_volumes(self, stack, content, selection):
        if not isinstance(selection, list) or not 1 <= len(selection) <= 20:
            raise ApiError("Choose between 1 and 20 volumes to clear.")
        fields = ("node", "name", "created")
        if any(
            not isinstance(item, dict)
            or any(
                not isinstance(item.get(key), str) or not 1 <= len(item[key]) <= 128
                for key in fields
            )
            for item in selection
        ):
            raise ApiError("Invalid volume selection.")
        reviewed = {tuple(item[key] for key in fields) for item in selection}
        latest = self.scan_stack_volumes(
            stack, content, {node for node, _, _ in reviewed}
        )
        allowed = {tuple(item[key] for key in fields) for item in latest["items"]}
        if not reviewed <= allowed or latest["warnings"]:
            raise ApiError(
                "A selected volume changed or its node is unavailable. Review the volumes again.",
                409,
            )
        grouped = {}
        for node, name, created in sorted(reviewed):
            grouped.setdefault(node, []).append({"name": name, "created": created})
        return grouped

    def deploy_stack(self, name, mode, directory, content, clear=None):
        args = ["deploy", "--detach=true", "--compose-file", "-"]
        settings=self.context.current_target.get() or {}
        if settings.get('registry_credentials'):args.append('--with-registry-auth')
        if mode == "prune":
            args.append("--prune")
        args.append(name)
        if mode != "replace":
            return self.run_cli(args, directory, content)

        self.run_cli(["config", "--compose-file", "-"], directory, content)
        removed = self.run_cli(["rm", "--detach=false", name])
        for node, items in (clear or {}).items():
            try:
                self.stack_volume_job(
                    node, name, "stack-volumes-remove", {"items": items}
                )
            except ApiError as error:
                raise ApiError(
                    "The old stack was removed. Volume cleanup did not finish and redeploy was skipped. Inspect the selected node volumes before retrying."
                    + (f" {error.message}" if error.status == 409 else ""),
                    error.status,
                    output=error.message,
                ) from error
        try:
            deployed = self.run_cli(args, directory, content)
        except ApiError as error:
            raise ApiError(
                "The old stack was removed. Redeploy did not complete successfully. Inspect the stack before retrying.",
                error.status,
                **error.details,
            ) from error
        return "\n".join(message for message in (removed, deployed) if message)

    def verify_rollout(self, name, services, *, timeout=90):
        filters = quote(json.dumps({"label": [f"com.docker.stack.namespace={name}"]}))
        deadline = time.monotonic() + timeout
        while True:
            observed = self.client.request(f"/services?status=true&filters={filters}")
            waiting = set(services)
            for service in observed:
                spec = service["Spec"]
                service_name = spec["Name"]
                if service_name not in waiting:
                    continue
                state = (service.get("UpdateStatus") or {}).get("State")
                if state in ("paused", "rollback_paused", "rollback_completed"):
                    outcome = "rolled back" if state == "rollback_completed" else "paused"
                    hint = self.rollout_hint(service)
                    raise OperationError(
                        f"Swarm {outcome} the rollout for {service_name}.{hint} "
                        "Inspect its tasks and correct the source before retrying.",
                        409,
                    )
                status = service.get("ServiceStatus") or {}
                desired = status.get("DesiredTasks")
                if (
                    desired is not None
                    and state not in ("updating", "rollback_started")
                    and status.get("RunningTasks", 0) + status.get("CompletedTasks", 0)
                    >= desired
                ):
                    waiting.remove(service_name)
            if not waiting:
                return "Stack rollout verified."
            if time.monotonic() >= deadline:
                names = ", ".join(sorted(waiting))
                hints = dict.fromkeys(
                    self.rollout_hint(service)
                    for service in observed
                    if service["Spec"]["Name"] in waiting
                )
                raise OperationError(
                    f"Swarm did not reach the desired state for {names}."
                    + "".join(hints)
                    + " Inspect the service tasks before retrying.",
                    504,
                )
            time.sleep(1)

    def rollout_hint(self, service):
        if not service.get("ID"):
            return ""
        filters = quote(json.dumps({"service": [service["ID"]]}))
        try:
            tasks = self.client.request(f"/tasks?filters={filters}")
        except ApiError:
            return ""
        started = (service.get("UpdateStatus") or {}).get("StartedAt")
        previous = service.get("PreviousSpec") or {}
        spec = (
            previous
            if (service.get("UpdateStatus") or {}).get("State") == "rollback_completed"
            else service["Spec"]
        )
        image = spec.get("TaskTemplate", {}).get("ContainerSpec", {}).get("Image")
        for task in tasks:
            status = task.get("Status") or {}
            task_image = task.get("Spec", {}).get("ContainerSpec", {}).get("Image")
            if task_image != image or (
                started and status.get("Timestamp", "") < started
            ):
                continue
            reason = (status.get("Err") or "").lower()
            if any(
                value in reason
                for value in (
                    "no such image", "pull access denied", "manifest unknown", "failed to pull"
                )
            ):
                return " A task could not pull its image. Check the image tag and registry access."
        return ""

    def stack_operation(self, name, operation, body=None, *, verify=False):
        valid_name(name)
        if operation not in ("preview", "validate", "deploy", "remove", "volumes"):
            raise ApiError("Unknown stack operation.", 404)
        self.client.manager()
        target = self.context.current_target.get()
        endpoint = (target.get("ssh_tunnel") or target["socket"]) if target else self.context.socket
        key = (endpoint, name)
        with self.lock:
            if key in self.deploying:
                raise ApiError("Another operation is running for this stack.", 409)
            self.deploying.add(key)
        try:
            if operation == "remove":
                if self.context.demo:
                    return {"output": "Demo mode: no changes were sent to Docker."}
                output = self.run_cli(["rm", "--detach=false", name])
                return {"output": output or "Docker finished processing stack removal."}
            saved = self.records(name)
            if not saved:
                raise ApiError("Save the stack source first.", 404)
            source, encrypted = json.loads(saved[0]), saved[1]
            sha = None
            with tempfile.TemporaryDirectory() as temp:
                target = Path(temp)
                if source["type"] == "editor":
                    compose = target / "docker-compose.yml"
                    compose.write_text(source["yaml"], encoding="utf-8")
                elif source["type"] == "folder":
                    target_settings = self.context.current_target.get() or {}
                    folder = within(
                        Path(
                            target_settings.get("stack_root", self.context.stack_root)
                        ).resolve(),
                        relative(source["folder"]),
                    )
                    compose = within(folder, Path("docker-compose.yml"))
                    if not compose.is_file():
                        compose = within(folder, Path("docker-compose.yaml"))
                elif source['type']=='git':
                    settings=self.context.current_target.get() or {}
                    compose,sha=checkout_git(source,settings.get('git_credentials',{}),target)
                else:
                    compose, sha = self.checkout(source, encrypted, target)
                content = self.read_compose(compose)
                if operation == "preview":
                    return {
                        "yaml": content,
                        "commit": sha,
                        "digest": hashlib.sha256(content.encode()).hexdigest(),
                    }
                if operation == "validate":
                    self.run_cli(
                        ["config", "--compose-file", "-"], compose.parent, content
                    )
                    return {"output": "Compose validation passed.", "commit": sha}
                tracked = "tracking_source" in body and operation == "deploy"
                if tracked:
                    if source != body["tracking_source"] or sha != body.get("commit"):
                        raise ApiError("The tracked source or branch changed before deployment.", 409)
                elif hashlib.sha256(content.encode()).hexdigest() != body.get("digest") or sha != body.get("commit"):
                    raise ApiError(
                        "The source changed. Preview it again before deploying.", 409
                    )
                expected = []
                if verify:
                    try:
                        definition = yaml.load(content, Loader=UniqueKeys)
                    except yaml.YAMLError as exc:
                        mark = getattr(exc, "problem_mark", None)
                        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
                        raise OperationError(f"The stack source has invalid YAML{where}.", 422) from exc
                    except ConfigError as exc:
                        raise OperationError("The stack source has invalid or duplicate YAML keys.", 422) from exc
                    services = definition.get("services") if isinstance(definition, dict) else None
                    if not isinstance(services, dict) or not services:
                        raise OperationError("The stack source must define at least one service.", 422)
                    expected = [f"{name}_{service}" for service in services]
                if tracked:
                    self.run_cli(
                        ["config", "--compose-file", "-"], compose.parent, content,
                        validation_details=True,
                    )
                if operation == "volumes":
                    return self.scan_stack_volumes(name, content)
                mode = body.get("mode", "update")
                if mode not in ("update", "prune", "replace"):
                    raise ApiError("Choose update, prune, or replace.")
                selection = body.get("clear_volumes", [])
                if not isinstance(selection, list) or (selection and mode != "replace"):
                    raise ApiError("Volume cleanup requires Replace stack.")
                clear = (
                    self.selected_stack_volumes(name, content, selection)
                    if selection
                    else None
                )
                if self.context.demo:
                    return {
                        "output": "Demo mode: no changes were sent to Docker.",
                        "commit": sha,
                    }
                output = self.deploy_stack(name, mode, compose.parent, content, clear)
                if verify:
                    output = self.verify_rollout(name, expected)
                self.source_store().deployed(name,sha)
                return {
                    "output": output or "Docker accepted the deployment.",
                    "commit": sha,
                }
        finally:
            with self.lock:
                self.deploying.remove(key)

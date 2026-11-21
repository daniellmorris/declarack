"""Stack sources, deployment and reviewed volume cleanup."""

import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import tarfile
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from contextvars import copy_context
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import yaml
from cryptography.fernet import Fernet, InvalidToken

from backend.adapters.docker.credentials import docker_config
from backend.adapters.docker.validation import (
    ARCHIVE_MAX,
    COMPOSE_MAX,
    relative,
    text_field,
    valid_name,
    within,
)
from backend.api_support import ApiError
from backend.compatibility import database_path
from backend.configuration_types import UniqueKeys
from backend.errors import ConfigError
from backend.sources.git import checkout as checkout_git
from backend.sources.git import definition as git_definition


class GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, message, headers, url):
        if (
            urlsplit(url).scheme != "https"
            or urlsplit(url).netloc != "codeload.github.com"
        ):
            raise ApiError("Unexpected GitHub redirect.", 502)
        return Request(url, headers={"User-Agent": "Declarack"})


class StackService:
    def __init__(self, context, client, jobs):
        self.context, self.client, self.jobs = context, client, jobs
        self.lock = threading.Lock()
        self.deploy_lock = threading.Lock()
        self.deploy_locks = {}
        self.cipher = None

    def storage_path(self):
        target = self.context.current_target.get()
        return (
            self.context.data / "targets" / target["_storage"]
            if target and target.get("_storage")
            else self.context.data
        )

    def feature_cipher(self):
        with self.lock:
            return self.init(self.storage_path())

    def stack_lock(self):
        target = self.context.current_target.get()
        if not target:
            return self.deploy_lock
        key = target.get("ssh_tunnel") or target["socket"]
        with self.lock:
            return self.deploy_locks.setdefault(key, threading.Lock())

    def init(self, directory=None):
        directory = directory or self.context.data
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(database_path(directory))) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS stacks (
                name TEXT PRIMARY KEY, source TEXT NOT NULL, token BLOB,
                deployed TEXT, commit_sha TEXT
            )""")
        keyfile = directory / "credential.key"
        try:
            with open(
                keyfile, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)
            ) as key:
                key.write(Fernet.generate_key())
        except FileExistsError:
            pass
        return Fernet(keyfile.read_bytes())

    def records(self, name=None):
        if (
            self.context.current_target.get()
            and not database_path(self.storage_path()).exists()
        ):
            return [] if name is None else None
        with closing(sqlite3.connect(database_path(self.storage_path()))) as db, db:
            if name is None:
                return db.execute(
                    "SELECT name,source,deployed,commit_sha,token IS NOT NULL FROM stacks ORDER BY name"
                ).fetchall()
            return db.execute(
                "SELECT source,token FROM stacks WHERE name=?", (name,)
            ).fetchone()

    def stack_sources(self):
        return {
            "items": [
                {
                    "name": name,
                    **json.loads(source),
                    "deployed": deployed,
                    "commit": sha,
                    "hasToken": bool(has_token),
                }
                for name, source, deployed, sha, has_token in self.records()
            ]
        }

    def save_stack(self, name, body=None):
        self.client.manager()
        valid_name(name)
        body = body or {}
        cipher = (
            self.feature_cipher() if self.context.current_target.get() else self.cipher
        )
        mode = body.get("type")
        saved_token = None
        if mode == "editor":
            source = {"type": mode, "yaml": text_field(body, "yaml", COMPOSE_MAX)}
        elif mode == "folder":
            folder = text_field(body, "folder")
            relative(folder)
            source = {"type": mode, "folder": folder}
        elif mode == "git":
            settings=self.context.current_target.get() or self.context.legacy_target or {}
            source=git_definition(body,settings.get('git_credentials',{}))
        elif mode == "github":
            repo = text_field(body, "repo")
            if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) or any(
                part in (".", "..") for part in repo.split("/")
            ):
                raise ApiError("Use a GitHub repository in owner/name format.")
            tag, user = text_field(body, "tag"), text_field(body, "user")
            if (
                not tag
                or any(
                    not part or part.startswith(".") or part.endswith(".lock")
                    for part in tag.split("/")
                )
                or ".." in tag
                or "@{" in tag
                or re.search(r"[\x00-\x20\x7f~^:?*\[\\]", tag)
                or tag.endswith(".")
            ):
                raise ApiError("Enter a valid Git tag.")
            compose_path = text_field(body, "path") or "docker-compose.yml"
            relative(compose_path)
            token = text_field(body, "token", 2048)
            source = {
                "type": mode,
                "repo": repo,
                "tag": tag,
                "user": user,
                "path": compose_path,
            }
            current = self.records(name)
            if token and not user:
                raise ApiError("Enter a GitHub username with the PAT.")
            if token:
                saved_token = cipher.encrypt(token.encode())
            elif user and current:
                old = json.loads(current[0])
                if old.get("repo") == repo and old.get("user") == user:
                    saved_token = current[1]
        else:
            raise ApiError("Choose a stack source.")
        with closing(sqlite3.connect(database_path(self.storage_path()))) as db, db:
            db.execute(
                """INSERT INTO stacks (name,source,token) VALUES (?,?,?)
                          ON CONFLICT(name) DO UPDATE SET source=excluded.source, token=excluded.token""",
                (name, json.dumps(source), saved_token),
            )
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
                    if self.context.current_target.get()
                    else self.cipher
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

    def run_cli(self, args, directory=None, content=None):
        # Pass only the runtime variables Docker needs. Keep dashboard credentials out of interpolation.
        env = {
            "PATH": os.environ["PATH"],
            "DOCKER_HOST": f"unix://{self.client.manager_socket()}",
            "DOCKER_CONFIG": "/etc/declarack/docker",
        }
        settings=self.context.current_target.get() or self.context.legacy_target or {}
        with docker_config(settings if args and args[0]=='deploy' else {}) as registry_directory, tempfile.TemporaryFile() as output:
            env['DOCKER_CONFIG']=registry_directory
            try:
                result = subprocess.run(
                    ["docker", "stack", *args],
                    cwd=directory,
                    env=env,
                    input=content.encode() if content is not None else b"",
                    stdout=output,
                    stderr=subprocess.STDOUT,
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
        settings=self.context.current_target.get() or self.context.legacy_target or {}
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
                    "The old stack was removed. Volume cleanup did not finish and redeploy was skipped. Inspect the selected node volumes before retrying.",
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

    def stack_operation(self, name, operation, body=None):
        valid_name(name)
        if operation not in ("preview", "validate", "deploy", "remove", "volumes"):
            raise ApiError("Unknown stack operation.", 404)
        self.client.manager()
        lock = self.stack_lock()
        if not lock.acquire(blocking=False):
            raise ApiError("Another stack operation is running.", 409)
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
                    target_settings = (
                        self.context.current_target.get()
                        or self.context.legacy_target
                        or {}
                    )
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
                    settings=self.context.current_target.get() or self.context.legacy_target or {}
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
                if hashlib.sha256(content.encode()).hexdigest() != body.get(
                    "digest"
                ) or sha != body.get("commit"):
                    raise ApiError(
                        "The source changed. Preview it again before deploying.", 409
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
                with (
                    closing(sqlite3.connect(database_path(self.storage_path()))) as db,
                    db,
                ):
                    db.execute(
                        "UPDATE stacks SET deployed=strftime('%Y-%m-%dT%H:%M:%SZ','now'), commit_sha=? WHERE name=?",
                        (sha, name),
                    )
                return {
                    "output": output or "Docker accepted the deployment.",
                    "commit": sha,
                }
        finally:
            lock.release()

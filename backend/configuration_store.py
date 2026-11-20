"""Revision-checked settings for a deployment-managed dashboard file."""

import hashlib
import os
from pathlib import Path
import stat
import tempfile
from threading import Lock

import yaml

from backend.dashboard_core import ConfigError, Dashboard, OperationError, UniqueKeys, mapping


class FileSettings:
    def __init__(self, path, writable=False):
        self.path = Path(path)
        self.writable = writable
        self.lock = Lock()

    def read(self):
        with self.path.open("rb") as source:
            data = source.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            raise OperationError("Dashboard config exceeds 1 MiB.")
        return {"yaml": data.decode(), "revision": hashlib.sha256(data).hexdigest(), "writable": self.writable}

    @staticmethod
    def validate(content, dashboard, previous):
        if not isinstance(content, str) or len(content.encode()) > 1024 * 1024:
            raise OperationError("Provide a YAML configuration under 1 MiB.")
        try:
            data = mapping(yaml.load(content, Loader=UniqueKeys), "dashboard")
            original = yaml.load(previous, Loader=UniqueKeys)
            if any(data.get(key) != original.get(key) for key in ("operations", "features", "auth", "legacy_workspace")):
                raise ConfigError("Operation definitions, feature definitions, and authentication are managed through deployment.")
            updated = Dashboard(data, dashboard.registry)
            if updated.legacy_workspace and updated.targets[updated.legacy_workspace][0] != dashboard.targets[dashboard.legacy_workspace][0]:
                raise ConfigError("The legacy workspace target is managed through deployment.")
            return updated
        except (ConfigError, yaml.YAMLError, TypeError) as exc:
            raise OperationError(str(exc)) from exc

    def write(self, content, revision, dashboard):
        if not self.writable:
            raise OperationError("This configuration is mounted read-only.", 409)
        with self.lock:
            current = self.read()
            if revision != current["revision"]:
                raise OperationError("The config changed. Reload it before saving.", 409)
            updated = self.validate(content, dashboard, current["yaml"])
            try:
                self.replace(self.path.with_name(self.path.name + ".previous"), current["yaml"])
                self.replace(self.path, content)
            except OSError as exc:
                raise OperationError("Could not save the dashboard config. Mount a writable directory to enable atomic replacement.", 409) from exc
            return updated, self.read()

    def replace(self, destination, content):
        mode = stat.S_IMODE(self.path.stat().st_mode)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) as temp:
            path = Path(temp.name)
            try:
                temp.write(content)
                temp.flush()
                os.fchmod(temp.fileno(), mode)
                os.fsync(temp.fileno())
                os.replace(path, destination)
            finally:
                path.unlink(missing_ok=True)


class SwarmSettings(FileSettings):
    def __init__(self, path, call, service, mount):
        super().__init__(path, writable=True)
        self.call, self.service, self.mount = call, service, mount

    def snapshot(self):
        from base64 import b64decode
        from urllib.parse import quote

        service = self.call("/services/" + quote(self.service, safe=""))
        configs = service["Spec"]["TaskTemplate"]["ContainerSpec"].get("Configs", [])
        attachment = next((item for item in configs if item.get("File", {}).get("Name") == self.mount), None)
        if attachment is None:
            raise OperationError("Could not find the dashboard config mount on the Swarm service.", 409)
        config = self.call("/configs/" + attachment["ConfigID"])
        data = b64decode(config["Spec"]["Data"]).decode()
        return service, attachment, config, data

    def read(self):
        service, _, config, data = self.snapshot()
        return {"yaml": data, "revision": f"{service['Version']['Index']}:{config['ID']}",
                "writable": True, "applyLabel": "Apply and redeploy"}

    def write(self, content, revision, dashboard):
        from base64 import b64encode
        from uuid import uuid4

        if isinstance(content, str) and len(content.encode()) > 500 * 1024:
            raise OperationError("Swarm configs are limited to 500 KiB.")
        with self.lock:
            service, attachment, config, previous = self.snapshot()
            version = service["Version"]["Index"]
            if revision != f"{version}:{config['ID']}":
                raise OperationError("The service config changed. Reload before applying.", 409)
            self.validate(content, dashboard, previous)
            name = config["Spec"]["Name"].split("-declarack-rev-")[0][:40] + "-declarack-rev-" + uuid4().hex[:8]
            new = self.call("/configs/create", "POST", {"Name": name, "Data": b64encode(content.encode()).decode(),
                            "Labels": config["Spec"].get("Labels") or {}})
            attachment.update(ConfigID=new["ID"], ConfigName=name)
            # Keep the previous config mounted in the previous service spec for Docker rollback.
            self.call(f"/services/{service['ID']}/update?version={version}", "POST", service["Spec"])
            return dashboard, {"yaml": content, "writable": False, "message": "Config submitted. Swarm will redeploy the dashboard."}


class GitHubSettings(FileSettings):
    def __init__(self, path, repository, branch, config_path, token):
        import re

        super().__init__(path, writable=bool(token))
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) or any(part in (".", "..") for part in repository.split("/")):
            raise ConfigError("Use owner/repository for Git config storage.")
        if not branch or not config_path or config_path.startswith("/") or ".." in config_path.split("/"):
            raise ConfigError("Set a Git branch and repo-relative config path.")
        self.repository, self.branch, self.config_path, self.token = repository, branch, config_path, token

    def github(self, path, method="GET", data=None):
        import json
        from urllib.error import HTTPError, URLError
        from urllib.request import HTTPRedirectHandler, Request, build_opener

        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self, *args):
                return None

        headers = {"Accept": "application/vnd.github+json", "User-Agent": "Declarack"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = Request(f"https://api.github.com/repos/{self.repository}{path}", method=method,
                          data=json.dumps(data).encode() if data is not None else None, headers=headers)
        try:
            with build_opener(NoRedirect()).open(request, timeout=15) as response:
                raw = response.read(2 * 1024 * 1024 + 1)
                if len(raw) > 2 * 1024 * 1024:
                    raise OperationError("GitHub response exceeds 2 MiB.", 502)
                return json.loads(raw)
        except HTTPError as exc:
            raise OperationError(f"GitHub config storage returned HTTP {exc.code}.", 409 if exc.code in (409, 422) else 502) from exc
        except (OSError, URLError, ValueError) as exc:
            raise OperationError("Could not read the GitHub config storage response.", 502) from exc

    def snapshot(self):
        from base64 import b64decode
        from urllib.parse import quote

        ref = self.github("/git/ref/heads/" + quote(self.branch, safe="/"))["object"]["sha"]
        file = self.github("/contents/" + quote(self.config_path, safe="/") + "?ref=" + quote(ref, safe=""))
        return ref, file["sha"], b64decode(file["content"]).decode()

    def read(self):
        ref, blob, data = self.snapshot()
        return {"yaml": data, "revision": f"{ref}:{blob}", "writable": self.writable, "applyLabel": "Open pull request"}

    def write(self, content, revision, dashboard):
        from base64 import b64encode
        from urllib.parse import quote
        from uuid import uuid4

        if not self.writable:
            raise OperationError("Git config storage has no write credential.", 409)
        with self.lock:
            ref, blob, previous = self.snapshot()
            if revision != f"{ref}:{blob}":
                raise OperationError("The Git revision changed. Reload before opening a pull request.", 409)
            self.validate(content, dashboard, previous)
            if content == previous:
                raise OperationError("There are no config changes to submit.")
            branch = "declarack/config-" + uuid4().hex[:12]
            self.github("/git/refs", "POST", {"ref": "refs/heads/" + branch, "sha": ref})
            self.github("/contents/" + quote(self.config_path, safe="/"), "PUT", {
                "message": "Update dashboard configuration", "content": b64encode(content.encode()).decode(),
                "sha": blob, "branch": branch,
            })
            pull = self.github("/pulls", "POST", {"title": "Update dashboard configuration", "head": branch, "base": self.branch})
            return dashboard, {"yaml": content, "writable": True, "applyLabel": "Open pull request",
                               "revision": revision, "message": f"Pull request #{pull['number']} created.", "url": pull["html_url"]}

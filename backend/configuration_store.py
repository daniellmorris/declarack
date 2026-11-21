"""Revision-checked settings for a deployment-managed dashboard file."""

import hashlib
import os
import secrets
import stat
import tempfile
from pathlib import Path
from threading import Lock

import yaml

from backend.configuration_loader import (
    MAX_BYTES,
    MAX_FILES,
    configuration_snapshot,
    merge_config,
)
from backend.configuration_types import UniqueKeys, mapping
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError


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
            if any(data.get(key) != original.get(key) for key in ("operations", "features", "integration_templates", "auth", "legacy_workspace")):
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


class FolderSettings(FileSettings):
    """Source-preserving folder settings with optional atomic new-file creation."""
    def __init__(self, path, writable=False):
        super().__init__(path, writable=False)
        self.creatable = writable

    def read(self):
        try:
            snapshot = configuration_snapshot(self.path)
        except ConfigError as error:
            raise OperationError(str(error)) from error
        return {key: snapshot[key] for key in ('yaml', 'revision', 'files')} | {
            'writable': False, 'directory': True, 'reloadable': True, 'creatable': self.creatable, 'editable': self.creatable,
            'message': 'Edit the source files, then reload the complete merged configuration.'}

    def new_path(self, name, existing=False):
        if not self.creatable:
            raise OperationError('Enable DECLARACK_CONFIG_EDIT=1 and mount a writable config directory to add files.', 409)
        if not isinstance(name, str) or not name or len(name.encode()) > 240 or "\\" in name or "\0" in name:
            raise OperationError('Provide a relative .yaml or .yml file path.')
        relative = Path(name)
        if relative.is_absolute() or any(part.startswith('.') for part in relative.parts) or relative.suffix.lower() not in ('.yaml', '.yml'):
            raise OperationError('Use a visible relative .yaml/.yml path without parent references.')
        root = self.path.resolve()
        destination = root / relative
        if not destination.resolve().is_relative_to(root):
            raise OperationError('The new file must stay inside the configured directory.')
        parent = root
        for part in relative.parts[:-1]:
            parent = parent / part
            if parent.is_symlink():
                raise OperationError('New files cannot be created through symlink directories.')
        if existing:
            if destination.is_symlink() or not destination.is_file():
                raise OperationError('Select an existing regular YAML source file.', 409)
        elif destination.exists() or destination.is_symlink():
            raise OperationError('That file already exists. Choose a new filename.', 409)
        return relative

    def preview_new(self, name, content, revision, dashboard, existing=False):
        relative = self.new_path(name, existing=existing)
        if not isinstance(content, str) or len(content.encode()) > MAX_BYTES:
            raise OperationError('Provide YAML text under 1 MiB.')
        try:
            snapshot = configuration_snapshot(self.path)
            if revision != snapshot['revision']:
                raise OperationError('The config changed. Read source files again before creating the file.', 409)
            retained = [file for file in snapshot['files'] if not existing or file['path'] != relative.as_posix()]
            if len(retained) >= MAX_FILES or sum(len(file['yaml'].encode()) for file in retained) + len(content.encode()) > MAX_BYTES:
                raise OperationError('The resulting configuration exceeds the file-count or 1 MiB limit.')
            files = [*retained, {'path': relative.as_posix(), 'yaml': content}]
            merged = {}
            for file in sorted(files, key=lambda item: item['path']):
                try:
                    document = yaml.load(file['yaml'], Loader=UniqueKeys)
                    fragment = {} if document is None else mapping(document, file['path'])
                except (ConfigError, yaml.YAMLError) as error:
                    raise ConfigError(f"{file['path']}: {error}") from error
                merged = merge_config(merged, fragment)
            return Dashboard(merged, dashboard.registry)
        except ConfigError as error:
            raise OperationError(str(error)) from error

    def create(self, name, content, revision, dashboard):
        with self.lock:
            self.preview_new(name, content, revision, dashboard)
            relative = self.new_path(name)
            if configuration_snapshot(self.path)['revision'] != revision:
                raise OperationError('The config changed during validation. Retry after reading source files.', 409)
            # Walk directories by descriptor without following replaced symlinks.
            directory = None
            temporary = '.declarack-' + secrets.token_hex(8) + '.tmp'
            temporary_created = False
            try:
                directory = os.open(self.path.resolve(), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                for part in relative.parts[:-1]:
                    try:
                        following = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                    except FileNotFoundError:
                        owner = os.fstat(directory)
                        os.mkdir(part, mode=0o700, dir_fd=directory)
                        following = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                        try:
                            if os.geteuid() == 0:
                                os.fchown(following, owner.st_uid, owner.st_gid)
                        except OSError:
                            os.close(following)
                            raise
                    os.close(directory)
                    directory = following
                fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
                temporary_created = True
                with os.fdopen(fd, 'w', encoding='utf-8') as source:
                    if os.geteuid() == 0:
                        owner = os.fstat(directory)
                        os.fchown(source.fileno(), owner.st_uid, owner.st_gid)
                    source.write(content)
                    source.flush()
                    os.fsync(source.fileno())
                # Atomic no-overwrite publication; readers never see a partial YAML file.
                os.link(temporary, relative.name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
            except FileExistsError as error:
                raise OperationError('That file already exists. Choose a new filename.', 409) from error
            except OSError as error:
                raise OperationError('Could not create the file. Check the writable config directory and permissions.', 409) from error
            finally:
                if temporary_created:
                    try: os.unlink(temporary, dir_fd=directory)
                    except FileNotFoundError: pass
                if directory is not None:
                    os.close(directory)
            return {**self.read(), 'created_path': relative.as_posix(), 'message': 'File created. Reload configuration to apply it.'}

    def update(self, name, content, revision, dashboard):
        with self.lock:
            self.preview_new(name, content, revision, dashboard, existing=True)
            relative = self.new_path(name, existing=True)
            directory = None
            temporary = '.declarack-' + secrets.token_hex(8) + '.tmp'
            backup = temporary + '.previous'
            created = False
            backup_created = False
            try:
                directory = os.open(self.path.resolve(), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                for part in relative.parts[:-1]:
                    following = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                    os.close(directory)
                    directory = following
                original = os.stat(relative.name, dir_fd=directory, follow_symlinks=False)
                if not stat.S_ISREG(original.st_mode):
                    raise OperationError('Select an existing regular YAML source file.', 409)
                fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             stat.S_IMODE(original.st_mode), dir_fd=directory)
                created = True
                with os.fdopen(fd, 'w', encoding='utf-8') as source:
                    if os.geteuid() == 0:
                        os.fchown(source.fileno(), original.st_uid, original.st_gid)
                    os.fchmod(source.fileno(), stat.S_IMODE(original.st_mode))
                    source.write(content)
                    source.flush()
                    os.fsync(source.fileno())
                if configuration_snapshot(self.path)['revision'] != revision:
                    raise OperationError('The config changed during validation. Read source files again before saving.', 409)
                # Keep the previous source and replace only the selected file.
                os.link(relative.name, backup, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
                backup_created = True
                os.replace(backup, relative.name + '.previous', src_dir_fd=directory, dst_dir_fd=directory)
                backup_created = False
                os.replace(temporary, relative.name, src_dir_fd=directory, dst_dir_fd=directory)
                created = False
            except OSError as error:
                raise OperationError('Could not save the source file. Check the writable directory and permissions.', 409) from error
            except ConfigError as error:
                raise OperationError(str(error)) from error
            finally:
                if directory is not None:
                    for filename, present in ((temporary, created), (backup, backup_created)):
                        if present:
                            try: os.unlink(filename, dir_fd=directory)
                            except FileNotFoundError: pass
                    os.close(directory)
            return {**self.read(), 'saved_path': relative.as_posix(),
                    'message': 'File saved. Reload configuration to apply it.'}

    def write(self, content, revision, dashboard):
        raise OperationError('Folder configuration is edited in its source files. Use Reload configuration to apply changes.', 409)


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

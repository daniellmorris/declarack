"""Standalone Compose workflows. Register alongside the Docker adapter.

Reported Docker host paths are metadata only. Only explicitly saved sources are
read or executed. The Docker CLI with its Compose v2 plugin is a runtime dependency.
"""
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlencode

from backend.adapters.docker.credentials import docker_config
from backend.adapters.docker.git_deployments import (
    require_tracking_access,
    tracking_status,
)
from backend.adapters_support import MAX_OUTPUT
from backend.compatibility import setting
from backend.errors import ConfigError, OperationError
from backend.sources.git import cached_checkout, source_identity
from backend.sources.git import definition as git_definition
from backend.ssh_transport import docker_socket
from backend.storage import get_storage
from backend.storage.documents import scope_key

PROJECT = "com.docker.compose.project"
ACTIONS = {"list", "inspect", "resources", "host_source", "credentials", "save", "preview", "validate", "up", "stop", "start", "restart", "down"}
WRITES = {"up", "stop", "start", "restart", "down"}
_LOCKS = {}
_LOCK_GUARD = threading.Lock()


def run(command, *, cwd=None, script=b"", timeout=120, env=None):
    """Bound output on disk, preserve CLI diagnostics, never invoke a shell."""
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        try:
            result = subprocess.run(command, cwd=cwd, input=script, stdout=output,
                                    stderr=errors, timeout=timeout, check=False, **({"env":env} if env is not None else {}))
        except subprocess.TimeoutExpired as exc:
            raise OperationError("Compose command timed out; check project state before retrying.", 504) from exc
        except OSError as exc:
            raise OperationError("Docker CLI with Compose v2 is required.", 502) from exc
        output.seek(0)
        raw = output.read(MAX_OUTPUT + 1)
        errors.seek(0)
        diagnostics = errors.read(MAX_OUTPUT + 1)
    if len(raw) > MAX_OUTPUT:
        raise OperationError("Compose result exceeds 2 MiB.", 502)
    if result.returncode:
        raise OperationError((diagnostics + raw)[:MAX_OUTPUT].decode(errors="replace") or f"Compose exited with status {result.returncode}.", 502)
    return raw.decode(errors="replace")


def name_checked(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", name):
        raise OperationError("Use a lowercase Compose project name (letters, numbers, hyphens, underscores; max 63).")
    return name


def within(root, relative):
    part = Path(relative)
    if part.is_absolute() or ".." in part.parts or not relative or "\0" in relative:
        raise OperationError("Use a relative path inside the configured stack_root.")
    path = (root / part).resolve()
    if not path.is_relative_to(root.resolve()):
        raise OperationError("Source paths must stay inside the configured stack_root.")
    return path


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            output.write(text)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class Compose:
    def __init__(self, services):
        self.services = services

    def storage(self, target):
        root = Path(setting("DECLARACK_DATA", "/data")).resolve()
        key = target.get("_storage")
        if key:
            # Match Dashboard's target namespace, but do not allow path traversal.
            if not isinstance(key, str) or key in (".", "..") or "/" in key or "\\" in key:
                raise OperationError("Invalid target storage namespace.")
            root = root / "targets" / key
        return root / "compose"

    def command(self, target):
        return ["docker", "--host", "unix://" + docker_socket(target), "compose"]

    def source_store(self,target):
        storage=self.services['storage']() if 'storage' in self.services else get_storage(Path(setting('DECLARACK_DATA','/data')))
        return storage.documents('docker.compose',scope_key(target))

    def sources(self,target):
        return {row['name']:json.loads(bytes(row['content'])) for row in self.source_store(target).list()}

    def source(self, target, name):
        source = self.sources(target).get(name)
        if source is None:
            raise OperationError("Source unavailable. Save inline YAML, a mounted folder, or a Git source first; Docker host paths are not imported.", 409)
        return source

    def location(self, target, name, source):
        if source["type"] == "inline":
            path=self.storage(target)/name/'compose.yaml'
            atomic_write(path,source['yaml'])
            return path
        root = Path(target.get("stack_root", setting("DECLARACK_STACK_ROOT", "/stacks"))).resolve()
        folder = within(root, source["folder"])
        return within(folder, source.get("path") or "compose.yaml")

    def call(self, target, path):
        return self.services["docker_request"](path, socket_path=docker_socket(target))

    def host_root(self, target):
        # A local filesystem mount does not describe a remote SSH engine's host.
        root = target.get("host_root")
        if root is None and not target.get("ssh_tunnel"):
            root = setting("DECLARACK_COMPOSE_HOST_ROOT")
        if not root:
            return None
        path = Path(root)
        if not path.is_absolute():
            raise OperationError("Compose host_root must be an absolute mounted directory.")
        return path.resolve()

    def host_files(self, target, reported):
        root = self.host_root(target)
        if not root:
            return []
        paths = reported if isinstance(reported, list) else str(reported or "").split(",")
        result = []
        for value in paths[:16]:
            value = str(value).strip()
            if not value:
                continue
            record = {"path": value, "available": False}
            try:
                path = Path(value)
                if not path.is_absolute() or ".." in path.parts or "\0" in value:
                    raise ValueError("Reported path is not an absolute host path.")
                mapped = (root / value.lstrip("/")).resolve()
                if not mapped.is_relative_to(root):
                    raise ValueError("File link resolves outside the host mount.")
                record["mapped_path"] = str(mapped)
                if not mapped.is_file():
                    raise ValueError("Missing or inaccessible in the host mount.")
                if not os.access(mapped, os.R_OK):
                    raise ValueError("File is not readable by the dashboard process.")
                if mapped.stat().st_size > 512 * 1024:
                    raise ValueError("File exceeds the 512 KiB viewing limit.")
                record["available"] = True
            except (ValueError, OSError) as error:
                record["error"] = str(error)
            result.append(record)
        return result

    def read_host_file(self, target, record):
        # Resolve links within the configured mount, then open each component
        # without following replacement symlinks between validation and read.
        root = self.host_root(target)
        relative = Path(record["mapped_path"]).relative_to(root)
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        file_fd = None
        try:
            for component in relative.parts[:-1]:
                following = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                os.close(directory)
                directory = following
            file_fd = os.open(relative.parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            metadata = os.fstat(file_fd)
            if not stat.S_ISREG(metadata.st_mode):
                raise ValueError("Reported Compose source is not a regular file.")
            with os.fdopen(file_fd, "rb") as source:
                file_fd = None
                content = source.read(512 * 1024 + 1)
            if len(content) > 512 * 1024:
                raise ValueError("File exceeds the 512 KiB viewing limit.")
            return content.decode("utf-8-sig")
        finally:
            if file_fd is not None:
                os.close(file_fd)
            os.close(directory)

    def host_source(self, target, name):
        if not self.host_root(target):
            raise OperationError("Configure host_root or DECLARACK_COMPOSE_HOST_ROOT to view host files.", 409)
        entry = next((row for row in self.inventory(target)["items"] if row["name"] == name), None)
        if entry is None:
            raise OperationError("Compose project not found.", 404)
        files = self.host_files(target, entry.get("configFiles"))
        output = []
        total = 0
        for record in files:
            if record["available"]:
                try:
                    content = self.read_host_file(target, record)
                    total += len(content.encode())
                    if total > MAX_OUTPUT:
                        raise ValueError("Combined source files exceed 2 MiB.")
                    record["yaml"] = content
                except (OSError, ValueError, UnicodeError) as error:
                    record.update(available=False, error=str(error))
            output.append("# " + record["path"] + "\n" + (record.get("yaml", "# " + record.get("error", "Unavailable"))))
        return {"files": files, "yaml": "\n---\n".join(output) if output else "No Compose config paths were reported by Docker."}

    def resources(self, target, name=None):
        filters = {"label": [PROJECT + "=" + name if name else PROJECT]}
        query = urlencode({"filters": json.dumps(filters)})
        return {
            "containers": self.call(target, "/containers/json?all=true&" + query) or [],
            "networks": self.call(target, "/networks?" + query) or [],
            "volumes": (self.call(target, "/volumes?" + query) or {}).get("Volumes") or [],
        }

    def inventory(self, target):
        warning = None
        try:
            entries = json.loads(run(self.command(target) + ["ls", "--all", "--format", "json"]))
            if not isinstance(entries, list) or any(not isinstance(row, dict) or not row.get("Name") for row in entries):
                raise ValueError("Invalid Compose inventory")
            projects = {row["Name"]: {"name": row["Name"], "status": row.get("Status", "unknown"),
                                      "configFiles": row.get("ConfigFiles", ""), "discovered": True} for row in entries}
        except (OperationError, ValueError, TypeError):
            warning = "Compose CLI inventory unavailable; using project labels (including stopped containers and retained resources)."
            projects = {}
            for kind, rows in self.resources(target).items():
                for row in rows:
                    labels = row.get("Labels") or {}
                    name = labels.get(PROJECT)
                    if not name:
                        continue
                    entry = projects.setdefault(name, {"name": name, "status": "label-discovered", "discovered": True, "configFiles": ""})
                    if labels.get(PROJECT + ".config_files"):
                        entry["configFiles"] = labels[PROJECT + ".config_files"]
        for name, source in self.sources(target).items():
            projects.setdefault(name, {"name": name, "status": "not discovered", "discovered": False, "configFiles": ""})
            projects[name].update(type=source["type"], saved=True, commit=source.get("commit"))
            if source["type"] == "git":
                projects[name]["tracking"] = tracking_status(
                    self.source_store(target).storage, target, name,
                    {key: value for key, value in source.items() if key != "commit"},
                )
        for entry in projects.values():
            entry.setdefault("saved", False)
            entry.setdefault("type", "unavailable")
            entry["managementStatus"] = "Managed by Declarack" if entry["saved"] else "Discovered only"
            entry["sourceAvailability"] = "Saved source; availability checked on open" if entry["saved"] else "Unavailable: explicitly save a source to manage"
            if self.host_root(target):
                entry["hostFiles"] = self.host_files(target, entry.get("configFiles"))
                entry["hostFilesConfigured"] = bool(entry["hostFiles"])
                available = sum(record["available"] for record in entry["hostFiles"])
                entry["hostSourceAvailability"] = f"{available} of {len(entry['hostFiles'])} reported files accessible"
                if not entry["saved"] and available:
                    entry["sourceAvailability"] = "Host file available for viewing; no saved deployment source"
        return {"items": sorted(projects.values(), key=lambda row: row["name"]), "warning": warning}

    def authenticated_run(self, target, command, **options):
        if not target.get('registry_credentials'):return run(command,**options)
        with docker_config(target, compose=True) as directory:
            return run(command,env={**os.environ,'DOCKER_CONFIG':directory},**options)

    def resolved(self, target, name):
        source = self.source(target, name)
        commit = None
        if source["type"] == "git":
            path, commit = cached_checkout(source, target.get("git_credentials", {}), self.storage(target) / name / "git")
        else:
            path = self.location(target, name, source)
        if not path.is_file():
            raise OperationError("Saved Compose source is inaccessible in the dashboard filesystem.", 409)
        # Resolve .env, env_file, paths and interpolation in the source directory.
        try:
            content = run(self.command(target) + ["--project-name", name, "--project-directory", str(path.parent),
                                                 "--file", str(path), "config"], cwd=path.parent)
        except OperationError as error:
            if commit and str(path) in str(error):
                raise OperationError(
                    str(error).replace(str(path), source["git_path"]), error.status
                ) from error
            raise
        digest = hashlib.sha256((str(path) + "\0" + content).encode()).hexdigest()
        return path, content, digest, commit

    def inspect(self, target, name):
        entry = next((row for row in self.inventory(target)["items"] if row["name"] == name), {"name": name, "saved": False})
        if entry["saved"]:
            source = self.source(target, name)
            entry.update(source)
            if source["type"] == "git":
                entry["sourceAvailability"] = "Checked when previewing or deploying"
                entry["sourceDependency"] = "Declarack retrieves this Compose source from Git."
                return entry
            try:
                if source["type"] == "mountedfolder":
                    path = self.location(target, name, source)
                    entry["sourcePath"] = str(path)
                    entry["sourceAvailable"] = path.is_file()
                else:
                    entry["sourcePath"] = ""
                    entry["sourceAvailable"] = True
            except OperationError:
                entry["sourcePath"] = ""
                entry["sourceAvailable"] = False
            entry["sourceAvailability"] = "Available" if entry["sourceAvailable"] else "Saved source is inaccessible"
            entry["sourceDependency"] = (
                "The Compose file and supporting files remain in the mounted source folder. "
                "Keep it mounted and accessible for previews and lifecycle actions. "
                "Losing this mount does not stop running containers."
                if source["type"] == "mountedfolder" else
                "Compose YAML is stored in Declarack's database. Referenced environment files, "
                "build files and host bind mounts still need to be available separately."
            )
        else:
            entry.update(type="inline", sourceAvailable=False)
            entry["managementStatus"] = "Discovered only"
            entry["sourceDependency"] = (
                "Choose a mounted source folder or provide the original Compose YAML to manage this project. "
                "Registering its source does not restart containers or move application data. "
                "Keep the original project name and volume mappings."
            )
            if not entry.get("hostFilesConfigured"):
                entry["sourceAvailability"] = "Host paths are metadata only without a host mount. Save a source or configure a read-only host mount to view reported files."
        return entry

    def execute(self, target, action, inputs):
        if target.get("swarm"):
            raise OperationError("Compose projects require a standalone Docker target.", 409)
        if action not in ACTIONS and action != "tracked_up":
            raise OperationError("Unknown Compose operation.")
        if self.services.get("demo_mode"):
            raise OperationError("Compose workflows are unavailable in demo mode.", 409)
        if action == "list":
            return self.inventory(target)
        if action == "credentials":
            return {"items": [{"id": name, "label": f"{name} ({profile['host']})"}
                              for name, profile in target.get("git_credentials", {}).items()]}
        name = name_checked(inputs.get("name"))
        if action == "inspect":
            return self.inspect(target, name)
        # Serialize saved source changes and deployment per engine and storage scope.
        key = (target.get("ssh_tunnel") or docker_socket(target), str(self.storage(target)))
        with _LOCK_GUARD:
            lock = _LOCKS.setdefault(key, threading.Lock())
        with lock:
            if action == "resources":
                return self.resources(target, name)
            if action == "host_source":
                return self.host_source(target, name)
            if action == "save":
                mode = inputs.get("type")
                if mode == "inline":
                    content = inputs.get("yaml", "")
                    if not isinstance(content, str) or not content.strip() or len(content.encode()) > 512 * 1024 or "\0" in content:
                        raise OperationError("Enter inline Compose YAML (maximum 512 KiB).")
                    source = {"type": mode, "yaml": content}
                    atomic_write(self.storage(target) / name / "compose.yaml", content)
                elif mode == "mountedfolder":
                    source = {"type": mode, "folder": inputs.get("folder", ""), "path": inputs.get("path") or "compose.yaml"}
                    path = self.location(target, name, source)
                    if not path.is_file():
                        raise OperationError("Mounted Compose file is inaccessible in the dashboard filesystem.", 409)
                elif mode == "git":
                    source = git_definition(inputs, target.get("git_credentials", {}))
                else:
                    raise OperationError("Choose an inline, mounted folder, or Git source.")
                require_tracking_access(source)
                store = self.source_store(target)
                previous = store.get_json(name) or {}
                commit = previous.pop("commit", None)
                store.put_json(name, {**source, **({"commit": commit} if commit and source_identity(previous) == source_identity(source) else {})})
                return {"name": name, "saved": True, **source}
            path, content, digest, commit = self.resolved(target, name)
            if action == "preview":
                return {"yaml": content, "digest": digest, **({"commit": commit} if commit else {})}
            if action == "validate":
                return {"output": "Compose validation passed.", "digest": digest}
            tracked = action == "tracked_up"
            if tracked:
                source = self.source(target, name)
                if {key: value for key, value in source.items() if key != "commit"} != inputs["tracking_source"] or commit != inputs["commit"]:
                    raise OperationError("The tracked source or branch changed before deployment.", 409)
                action = "up"
            elif digest != inputs.get("digest"):
                raise OperationError("Source or resolved environment changed. Preview again before continuing.", 409)
            if type(inputs.get("remove_orphans", False)) is not bool:
                raise OperationError("remove_orphans must be a boolean.")
            args = [action]
            if action == "up":
                args += ["--wait", "--wait-timeout", "90"] if tracked else ["--detach"]
            if inputs.get("remove_orphans"):
                if action not in ("up", "down"):
                    raise OperationError("Remove orphans is supported only for up and down.")
                args += ["--remove-orphans"]
            # Execute exactly the resolved preview, never Docker's discovered hostpaths.
            runner=(lambda command,**options:self.authenticated_run(target,command,**options)) if action=='up' else run
            output = runner(self.command(target) + ["--project-name", name, "--project-directory", str(path.parent), "--file", "-"] + args,
                         cwd=path.parent, script=content.encode(), timeout=180)
            if commit and action == "up":
                source = self.source(target, name)
                self.source_store(target).put_json(name, {**source, "commit": commit})
            return {"output": output or "Compose completed. Volumes retained.", "digest": digest,
                    **({"commit": commit} if commit else {})}


def register(registry, services):
    workflow = Compose(services)

    def validate(binding, schema):
        if binding.get("action") not in ACTIONS:
            raise ConfigError("Unknown Compose workflow action.")

    registry.executor("docker.compose", "docker_socket", validate,
                      lambda target, binding, inputs: workflow.execute(target, binding["action"], inputs))

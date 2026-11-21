import base64
import binascii
import hashlib
import hmac
import http.client
import io
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import tarfile
import tempfile
import threading
import time
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar, copy_context
from contextlib import contextmanager

import yaml

from backend.compatibility import setting, database_path, is_worker, worker_expiry, LEGACY_WORKER_LABEL, LEGACY_ACTION_HEADER
from backend.configuration_loader import configuration_snapshot
from backend import node_agent
from backend.adapters_support import decode_output
from backend.configuration_store import FolderSettings, FileSettings, GitHubSettings, SwarmSettings
from backend.dashboard_core import ConfigError, Dashboard, OperationError, discover, load_yaml, read_credential, UniqueKeys
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

from cryptography.fernet import Fernet, InvalidToken
from flask import Flask, jsonify, request, send_from_directory
from waitress import serve
from backend.demo_data import demo_docker
from backend.ssh_transport import TunnelSpec, docker_socket, isolated_tunnels, pool

DEMO = setting("DECLARACK_MODE") == "demo"
PASSWORD = setting("DECLARACK_PASSWORD")
USERNAME = "admin"
DASHBOARD = None
LEGACY_TARGET = None
SETTINGS = None
SOCKET = os.environ.get("DOCKER_SOCKET", "/var/run/docker.sock")
WEB = Path(__file__).resolve().parents[1] / "frontend" / "dist"
STACK_ROOT = Path(setting("DECLARACK_STACK_ROOT", "/stacks")).resolve()
demo_dir = tempfile.TemporaryDirectory() if DEMO else None
DATA = Path(demo_dir.name if DEMO else setting("DECLARACK_DATA", "/data"))
COMPOSE_MAX = 512 * 1024
ARCHIVE_MAX = 16 * 1024 * 1024
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
RESOURCE_ID = re.compile(r"[a-z0-9]{12,64}")
DEPLOY_LOCK = threading.Lock()
FEATURE_TARGET = ContextVar("feature_target", default=None)
STORE_LOCK = threading.Lock()
DEPLOY_LOCKS = {}


@contextmanager
def feature_target(target):
    token = FEATURE_TARGET.set(target)
    try:
        yield
    finally:
        FEATURE_TARGET.reset(token)


def storage_path():
    target = FEATURE_TARGET.get()
    return DATA / "targets" / target["_storage"] if target and target.get("_storage") else DATA


def feature_cipher():
    with STORE_LOCK:
        return init(storage_path())


def stack_lock():
    target = FEATURE_TARGET.get()
    if not target:
        return DEPLOY_LOCK
    key = target.get("ssh_tunnel") or target["socket"]
    with STORE_LOCK:
        return DEPLOY_LOCKS.setdefault(key, threading.Lock())

AGENT_SLOTS = threading.BoundedSemaphore(3)
AGENT_IMAGE = setting("DECLARACK_AGENT_IMAGE", "")
HOST_METRICS = setting("DECLARACK_HOST_METRICS") == "1"
METRICS_DISK_PATH = setting("DECLARACK_HOST_DISK_PATH", "/etc")
WORKER_SOCKET = setting("DECLARACK_WORKER_SOCKET", "/var/run/docker.sock")
AGENT_LABEL = "io.declarack.worker-job"
AGENT_TTL = "io.declarack.worker-job.expires"
DEMO_VOLUMES = {
    "n1": {"gateway-cache": ["gateway.1"]},
    "n2": {"postgres-data": ["postgres.1"], "app-cache": []},
    "n3": {"postgres-data": [], "uploads": ["web.2"]},
    "n4": {"redis-data": ["redis.1"]},
}
DEMO_VOLUME_LOCK = threading.Lock()
DEMO_RESOURCES = {"configs": {}, "secrets": {}}
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024


class ApiError(Exception):
    def __init__(self, message, status=400, **details):
        super().__init__(message)
        self.message, self.status, self.details = message, status, details


class DockerConnection(http.client.HTTPConnection):
    def __init__(self, socket_path):
        super().__init__("localhost", timeout=15)
        self.socket_path = socket_path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


def manager_socket():
    target = FEATURE_TARGET.get() or LEGACY_TARGET
    return docker_socket(target) if target is not None else SOCKET


def docker(path, method="GET", body=None, *, binary=False, socket_path=None):
    conn = DockerConnection(socket_path or manager_socket())
    try:
        payload = json.dumps(body).encode() if body is not None else None
        conn.request(method, path, payload, {"Content-Type": "application/json"} if payload else {})
        response = conn.getresponse()
        raw = response.read(10 * 1024 * 1024 + 1)
        if len(raw) > 10 * 1024 * 1024:
            raise ApiError("Docker response exceeded 10 MB.", 502)
        if response.status >= 400:
            try:
                message = json.loads(raw).get("message", response.reason)
            except (ValueError, AttributeError):
                message = response.reason
            raise ApiError(message, response.status if response.status in (400, 404, 409) else 502)
        return raw if binary else json.loads(raw) if raw else None
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise ApiError(f"Docker request failed: {exc}", 502) from exc
    finally:
        conn.close()


def manager():
    if not DEMO and not docker("/info").get("Swarm", {}).get("ControlAvailable"):
        raise ApiError("Connect Declarack to an active Swarm manager.", 409)


def init(directory=None):
    directory = directory or DATA
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with sqlite3.connect(database_path(directory)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS stacks (
            name TEXT PRIMARY KEY, source TEXT NOT NULL, token BLOB,
            deployed TEXT, commit_sha TEXT
        )""")
    keyfile = directory / "credential.key"
    try:
        with open(keyfile, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as key:
            key.write(Fernet.generate_key())
    except FileExistsError:
        pass
    return Fernet(keyfile.read_bytes())


def records(name=None):
    if FEATURE_TARGET.get() and not database_path(storage_path()).exists():
        return [] if name is None else None
    with sqlite3.connect(database_path(storage_path())) as db:
        if name is None:
            return db.execute("SELECT name,source,deployed,commit_sha,token IS NOT NULL FROM stacks ORDER BY name").fetchall()
        return db.execute("SELECT source,token FROM stacks WHERE name=?", (name,)).fetchone()


def valid_name(value):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ApiError("Use a name of up to 64 letters, numbers, dots, underscores, or hyphens.")
    return value


def text_field(body, key, limit=512):
    value = body.get(key, "")
    if not isinstance(value, str) or len(value.encode()) > limit or "\x00" in value:
        raise ApiError(f"Invalid {key}.")
    return value


def json_body():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ApiError("Send a JSON object.")
    return body


def relative(value):
    path = Path(value)
    if not value or path.is_absolute() or ".." in path.parts or "\\" in value:
        raise ApiError("Use a relative path without parent directory references.")
    return path


def within(root, child):
    path = (root / child).resolve()
    if not path.is_relative_to(root):
        raise ApiError("The path must stay within the configured stack directory.")
    return path


@app.before_request
def authorize():
    if not DEMO:
        expected = "Basic " + base64.b64encode(f"{USERNAME}:{PASSWORD}".encode()).decode()
        if not hmac.compare_digest(request.headers.get("Authorization", "").encode(), expected.encode()):
            return "Declarack login required.", 401, {"WWW-Authenticate": 'Basic realm="Declarack", charset="UTF-8"'}
    if DASHBOARD is not None and not (DASHBOARD.legacy_workspace or LEGACY_TARGET is not None) and request.path.startswith("/api/") and not request.path.startswith("/api/v1/"):
        raise ApiError("Use operations configured for this dashboard.", 404)
    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        if request.headers.get("X-Declarack-Action", request.headers.get(LEGACY_ACTION_HEADER)) != "1" or request.headers.get("Sec-Fetch-Site") == "cross-site":
            raise ApiError("Action requires a request from Declarack.", 403)


@app.after_request
def headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(ApiError)
def handle_api_error(error):
    return jsonify(error=error.message, **error.details), error.status


@app.errorhandler(OperationError)
def handle_operation_error(error):
    return jsonify(error=str(error)), error.status


@app.get("/api/v1/targets")
def configured_targets():
    return {**DASHBOARD.public(), "settings": SETTINGS is not None} if DASHBOARD else {"targets": [], "legacy": True}


@app.route("/api/v1/settings", methods=["GET", "PUT"])
def dashboard_settings():
    global DASHBOARD
    if SETTINGS is None:
        raise ApiError("No configuration file is available.", 404)
    if request.method == "GET":
        return {**SETTINGS.read(), "reloadable": type(SETTINGS) in (FileSettings, FolderSettings)}
    body = json_body()
    with CONFIGURATION_RELOAD_LOCK:
        DASHBOARD, result = SETTINGS.write(body.get("yaml"), body.get("revision"), DASHBOARD)
        ensure_cleanup(DASHBOARD)
    return {**result, "reloadable": type(SETTINGS) in (FileSettings, FolderSettings)}


CONFIGURATION_RELOAD_LOCK = threading.Lock()


@app.post("/api/v1/settings/reload")
def reload_settings():
    global DASHBOARD
    if type(SETTINGS) not in (FileSettings, FolderSettings):
        raise ApiError("Reload is available for local file/folder configuration only.", 409)
    body = json_body()
    with CONFIGURATION_RELOAD_LOCK:
        try:
            snapshot = configuration_snapshot(SETTINGS.path)
            if body.get("revision") != snapshot["revision"]:
                raise OperationError("The source configuration changed. Read it again before reloading.", 409)
            candidate = Dashboard(snapshot["config"], DASHBOARD.registry)
            if candidate.auth_config != DASHBOARD.auth_config or candidate.username != USERNAME or (candidate.password or setting("DECLARACK_PASSWORD")) != PASSWORD:
                raise OperationError("Authentication changes require restarting Declarack.", 409)
            legacy = DASHBOARD.legacy_workspace
            if candidate.legacy_workspace != legacy or (legacy and candidate.targets[legacy][0] != DASHBOARD.targets[legacy][0]):
                raise OperationError("Legacy workspace changes require restarting Declarack.", 409)
            # Detect an external edit during validation before applying the candidate.
            if configuration_snapshot(SETTINGS.path)["revision"] != snapshot["revision"]:
                raise OperationError("The source configuration changed during validation. Retry reload.", 409)
        except ConfigError as error:
            raise OperationError(str(error)) from error
        DASHBOARD = candidate
        ensure_cleanup(DASHBOARD)
        return {"ok": True, "revision": snapshot["revision"], "message": "Configuration reloaded."}


@app.get('/api/v1/settings/integrations')
def integration_catalog():
    if SETTINGS is None or DASHBOARD is None:raise ApiError('Configuration settings are unavailable.',404)
    from backend.integration_templates import catalog
    try:return catalog(DASHBOARD,SETTINGS)
    except ConfigError as error:raise OperationError(str(error)) from error


@app.post('/api/v1/settings/integrations/<action>')
def setup_integration(action):
    if action not in ('preview','test','save'):raise ApiError('Unknown integration action.',404)
    from backend.integration_templates import preview
    body=json_body()
    with CONFIGURATION_RELOAD_LOCK:
        try:result,candidate=preview(DASHBOARD,SETTINGS,body)
        except ConfigError as error:raise OperationError(str(error)) from error
        if action=='save':
            if body.get('digest')!=result['digest']:raise ApiError('Review this integration again before saving.',409)
            saved=SETTINGS.create(result['path'],result['yaml'],result['revision'],DASHBOARD)
            from backend.integration_templates import path_prefix
            return {**saved,'path_prefix':path_prefix(saved['files'])}
    if action=='test':
        from backend.ssh_transport import isolated_tunnels
        try:
            with isolated_tunnels():candidate.probe(result['target_id'])
            return {'ok':True,'message':'Connection passed. The integration has not been saved or applied.'}
        except Exception as error:return {'ok':False,'message':str(error) or 'Connection failed.'}
    return result


@app.post("/api/v1/settings/files/validate")
def validate_new_configuration_file():
    if not isinstance(SETTINGS, FolderSettings):
        raise ApiError("Adding files requires folder-backed configuration.", 409)
    body = json_body()
    SETTINGS.preview_new(body.get("path"), body.get("yaml"), body.get("revision"), DASHBOARD, existing=body.get("existing") is True)
    return {"ok": True}


@app.post("/api/v1/settings/files")
def create_configuration_file():
    if not isinstance(SETTINGS, FolderSettings):
        raise ApiError("Adding files requires folder-backed configuration.", 409)
    body = json_body()
    with CONFIGURATION_RELOAD_LOCK:
        return SETTINGS.create(body.get("path"), body.get("yaml"), body.get("revision"), DASHBOARD)


@app.put("/api/v1/settings/files")
def update_configuration_file():
    if not isinstance(SETTINGS, FolderSettings):
        raise ApiError("Editing source files requires folder-backed configuration.", 409)
    body = json_body()
    with CONFIGURATION_RELOAD_LOCK:
        return SETTINGS.update(body.get("path"), body.get("yaml"), body.get("revision"), DASHBOARD)


OPERATION_RUNS = None
OPERATION_RUNS_LOCK = threading.Lock()


def operation_runs():
    global OPERATION_RUNS
    from backend.operation_runs import RunStore
    with OPERATION_RUNS_LOCK:
        if OPERATION_RUNS is None:OPERATION_RUNS=RunStore(DATA)
    return OPERATION_RUNS


@app.post('/api/v1/targets/<target_id>/features/<feature_id>/bulk/<action>')
def bulk_action(target_id,feature_id,action):
    if DASHBOARD is None:raise ApiError('Configure named targets first.',404)
    from backend import bulk_actions
    if action=='preview':return bulk_actions.prepare(DASHBOARD,target_id,feature_id,json_body())
    if action=='run':return bulk_actions.run(DASHBOARD,operation_runs(),target_id,feature_id,json_body())
    raise ApiError('Unknown bulk action.',404)


@app.get('/api/v1/runs')
def list_operation_runs():
    return operation_runs().list()


@app.get('/api/v1/runs/<run_id>')
def operation_run(run_id):
    return operation_runs().get(run_id)


CHECK_ENGINE = None
CHECK_ENGINE_LOCK = threading.Lock()


def check_engine():
    global CHECK_ENGINE
    from backend.checks import CheckEngine
    with CHECK_ENGINE_LOCK:
        if CHECK_ENGINE is None:
            CHECK_ENGINE = CheckEngine(DATA, lambda: DASHBOARD)
    return CHECK_ENGINE


@app.post("/api/v1/batches/<batch_id>/run")
def run_batch(batch_id):
    from backend.batches import run
    return run(DASHBOARD, batch_id, json_body())


@app.get("/api/v1/checks")
def checks_status():
    return check_engine().status()


@app.get("/api/v1/checks/<check_id>")
def check_details(check_id):
    return check_engine().status(check_id)


@app.post("/api/v1/checks/<check_id>/<action>")
def check_action(check_id, action):
    engine = check_engine()
    if action == 'run':
        engine.run(check_id)
    elif action in ('pause', 'resume'):
        return engine.pause(check_id, action == 'pause')
    else:
        raise ApiError('Unknown check action.', 404)
    return engine.status(check_id)


@app.post("/api/v1/settings/validate")
def validate_settings():
    if SETTINGS is None:
        raise ApiError("No configuration file is available.", 404)
    SETTINGS.validate(json_body().get("yaml"), DASHBOARD, SETTINGS.read()["yaml"])
    return {"ok": True}


@app.post("/api/v1/settings/test")
def test_settings():
    if SETTINGS is None:
        raise ApiError("No configuration file is available.", 404)
    body = json_body()
    preview = SETTINGS.validate(body.get("yaml"), DASHBOARD, SETTINGS.read()["yaml"])
    # Keep the single-target API available for existing callers.
    if "target" in body:
        if not isinstance(body["target"], str):
            raise ApiError("Enter the target ID.")
        with isolated_tunnels():
            return preview.probe(body["target"])

    def test_target(item):
        target_id, (settings, _, _, _) = item
        result = {"id": target_id, "label": settings.get("label", target_id)}
        try:
            with isolated_tunnels():
                preview.probe(target_id)
            return {**result, "ok": True, "message": "Connection passed."}
        except Exception as error:
            return {**result, "ok": False, "message": str(error) or "Connection failed."}

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(test_target, preview.targets.items()))
    passed = sum(result["ok"] for result in results)
    return {"ok": passed == len(results), "results": results,
            "passed": passed, "failed": len(results) - passed}



@app.post("/api/v1/targets/<target_id>/operations/<operation>/run")
def run_configured_operation(target_id, operation):
    if DASHBOARD is None:
        raise ApiError("Configure dashboard.yaml to use named operations.", 404)
    return jsonify(result=DASHBOARD.run(target_id, operation, json_body()))


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error="Request is too large."), 413


@app.get("/")
def index():
    return send_from_directory(WEB, "index.html")


@app.get("/assets/<path:name>")
def asset(name):
    return send_from_directory(WEB / "assets", name)


@app.get("/api/state")
def state():
    if DEMO:
        return {"mode": "demo"}
    info = docker("/info")
    swarm = info.get("Swarm", {})
    live = swarm.get("ControlAvailable")
    nodes = docker("/nodes") if live else []
    services = docker("/services?status=true") if live else []
    tasks = docker("/tasks") if live else []
    containers = docker("/containers/json?all=true")
    # Environment variables, mounts and labels can contain credentials.
    clean_services = []
    for service in services:
        spec = service["Spec"]
        if is_worker(spec.get("Labels", {})):
            continue
        template = spec["TaskTemplate"].get("ContainerSpec", {})
        clean_services.append({"ID": service["ID"], "ServiceStatus": service.get("ServiceStatus"),
            "Spec": {"Name": spec["Name"], "Mode": spec["Mode"],
                "Labels": {"com.docker.stack.namespace": spec.get("Labels", {}).get("com.docker.stack.namespace")},
                "TaskTemplate": {"ContainerSpec": {"Image": template.get("Image", "")}}}})
    service_ids = {service["ID"] for service in clean_services}
    tasks = [task for task in tasks if task.get("ServiceID") in service_ids]
    return {"mode": "swarm" if live else "docker", "name": info.get("Name"), "swarmState": swarm.get("LocalNodeState"),
            "nodes": [{"ID": n["ID"], "Description": {"Hostname": n.get("Description", {}).get("Hostname")},
                       "Spec": {k: n["Spec"].get(k) for k in ("Role", "Availability")},
                       "Status": n["Status"], "ManagerStatus": n.get("ManagerStatus")} for n in nodes],
            "services": clean_services,
            "tasks": [{k: task.get(k) for k in ("ID", "ServiceID", "NodeID", "Slot", "Status", "DesiredState")} for task in tasks],
            "containers": [{k: c.get(k) for k in ("Id", "Names", "Image", "State", "Status")} for c in containers]}


def network_fields(network):
    return {
        "id": network["Id"], "Id": network["Id"], "name": network["Name"], "driver": network["Driver"],
        "scope": network["Scope"], "stack": (network.get("Labels") or {}).get("com.docker.stack.namespace"),
        "ingress": network.get("Ingress", False), "internal": network.get("Internal", False),
        "attachable": network.get("Attachable", False), "ipv6": network.get("EnableIPv6", False),
        "ipamDriver": (network.get("IPAM") or {}).get("Driver"),
        "subnets": [{"subnet": item.get("Subnet"), "gateway": item.get("Gateway"), "range": item.get("IPRange")}
                    for item in (network.get("IPAM") or {}).get("Config") or []],
    }


@app.get("/api/networks")
def networks():
    return {"items": [network_fields(network) for network in docker("/networks")]}


@app.get("/api/networks/<network_id>")
def network_detail(network_id, call=None):
    if not re.fullmatch(r"[a-z0-9]{12,64}", network_id):
        raise ApiError("Unknown network.", 404)
    call = call or docker
    network = call("/networks/" + network_id)
    detail = network_fields(network)
    detail["containers"] = [
        {"id": item_id, "name": item.get("Name") or item_id, "ipv4": item.get("IPv4Address"), "ipv6": item.get("IPv6Address")}
        for item_id, item in (network.get("Containers") or {}).items()
    ]
    detail["services"] = []
    if detail["scope"] == "swarm" and call("/info").get("Swarm", {}).get("ControlAvailable"):
        for service in call("/services"):
            spec = service["Spec"]
            if is_worker(spec.get("Labels")):
                continue
            targets = {item.get("Target") for item in (spec.get("TaskTemplate", {}).get("Networks") or []) + (spec.get("Networks") or [])}
            targets.update(item.get("NetworkID") for item in (service.get("Endpoint") or {}).get("VirtualIPs") or [])
            if detail["id"] in targets or detail["name"] in targets:
                detail["services"].append({"id": service["ID"], "name": spec["Name"]})
    return detail


@app.get("/api/<kind>/<item_id>/logs")
def logs(kind, item_id):
    if kind not in ("services", "containers") or not RESOURCE_ID.fullmatch(item_id):
        raise ApiError("Unknown resource.", 404)
    raw = docker(f"/{kind}/{item_id}/logs?stdout=true&stderr=true&timestamps=true&tail=100", binary=True)
    return {"logs": log_text(raw)}


def log_text(raw):
    if len(raw) >= 8 and raw[0] in (0, 1, 2) and raw[1:4] == b"\0\0\0":
        frames, offset = [], 0
        while offset + 8 <= len(raw):
            end = offset + 8 + int.from_bytes(raw[offset+4:offset+8], "big")
            if end > len(raw):
                break
            frames.append(raw[offset+8:end])
            offset = end
        raw = b"".join(frames)
    return raw.decode(errors="replace")


@app.post("/api/<kind>/<item_id>/<action>")
def update(kind, item_id, action):
    if (kind, action) not in (("services", "scale"), ("nodes", "availability")) or not RESOURCE_ID.fullmatch(item_id):
        raise ApiError("Unknown resource action.", 404)
    manager()
    return apply_docker_update(docker, kind, item_id, action, json_body())


def apply_docker_update(call, kind, item_id, action, body):
    target = f"/{kind}/{item_id}"
    item = call(target)
    spec = item["Spec"]
    if action == "scale":
        replicas = body.get("replicas")
        if type(replicas) is not int or not 0 <= replicas <= 1000 or "Replicated" not in spec["Mode"]:
            raise ApiError("Choose 0 to 1000 replicas for a replicated service.")
        spec["Mode"]["Replicated"]["Replicas"] = replicas
    elif action == "restart":
        spec["TaskTemplate"]["ForceUpdate"] = spec["TaskTemplate"].get("ForceUpdate", 0) + 1
    else:
        availability = body.get("availability")
        if availability not in ("active", "pause", "drain"):
            raise ApiError("Invalid node availability.")
        spec["Availability"] = availability
    call(f"{target}/update?version={item['Version']['Index']}", "POST", spec)
    return {"ok": True}


@app.route("/api/resources/<kind>", methods=["GET", "POST"])
def resources(kind, body=None):
    if kind not in DEMO_RESOURCES:
        raise ApiError("Unknown resource type.", 404)
    manager()
    if body is not None or (request.method == "POST" and FEATURE_TARGET.get() is None):
        body = json_body() if body is None else body
        name = valid_name(body.get("name"))
        if "base64" in body:
            encoded = text_field(body, "base64", 700 * 1024)
            try:
                payload = base64.b64decode(encoded, validate=True)
            except binascii.Error as exc:
                raise ApiError("Invalid file data.") from exc
        else:
            payload = text_field(body, "data", 500 * 1024).encode()
        if not 0 < len(payload) <= 500 * 1024:
            raise ApiError("Provide between 1 byte and 500 KiB of content.")
        encoded = base64.b64encode(payload).decode()
        if DEMO:
            matching = DEMO_RESOURCES[kind]
            if name in matching:
                raise ApiError("Name already exists.", 409)
            matching[name] = {"ID": name, "Spec": {"Name": name, **({"Data": encoded} if kind == "configs" else {})}}
        else:
            docker(f"/{kind}/create", "POST", {"Name": name, "Data": encoded})
        return {"ok": True}, 201
    items = list(DEMO_RESOURCES[kind].values()) if DEMO else docker(f"/{kind}")
    usage = {}
    if not DEMO:
        for service in docker("/services"):
            template = service["Spec"]["TaskTemplate"].get("ContainerSpec", {})
            for ref in template.get(kind.capitalize(), []) or []:
                usage.setdefault(ref.get("ConfigID" if kind == "configs" else "SecretID"), []).append(service["Spec"]["Name"])
    return {"items": [{"id": item["ID"], "name": item["Spec"]["Name"], "created": item.get("CreatedAt"),
                       "usedBy": usage.get(item["ID"], [])} for item in items]}


@app.route("/api/resources/<kind>/<item_id>", methods=["GET", "DELETE"])
def resource(kind, item_id, remove=None):
    if kind not in DEMO_RESOURCES or not (NAME.fullmatch(item_id) if DEMO else RESOURCE_ID.fullmatch(item_id)):
        raise ApiError("Unknown resource.", 404)
    manager()
    removing = remove if remove is not None else request.method == "DELETE"
    if removing:
        if DEMO:
            DEMO_RESOURCES[kind].pop(item_id, None)
        else:
            docker(f"/{kind}/{item_id}", "DELETE")
        return {"ok": True}
    if kind == "secrets":
        raise ApiError("Docker does not return secret values.", 404)
    item = DEMO_RESOURCES[kind].get(item_id) if DEMO else docker(f"/{kind}/{item_id}")
    if not item:
        raise ApiError("Config not found.", 404)
    data = base64.b64decode(item["Spec"].get("Data", ""))
    try:
        return {"data": data.decode()}
    except UnicodeDecodeError:
        return {"base64": base64.b64encode(data).decode()}


@app.get("/api/stacks")
def stack_sources():
    return {"items": [{"name": name, **json.loads(source), "deployed": deployed, "commit": sha, "hasToken": bool(has_token)}
                      for name, source, deployed, sha, has_token in records()]}


@app.put("/api/stacks/<name>")
def save_stack(name, body=None):
    manager()
    valid_name(name)
    body = json_body() if body is None else body
    cipher = feature_cipher() if FEATURE_TARGET.get() else CIPHER
    mode = body.get("type")
    saved_token = None
    if mode == "editor":
        source = {"type": mode, "yaml": text_field(body, "yaml", COMPOSE_MAX)}
    elif mode == "folder":
        folder = text_field(body, "folder")
        relative(folder)
        source = {"type": mode, "folder": folder}
    elif mode == "github":
        repo = text_field(body, "repo")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) or any(part in (".", "..") for part in repo.split("/")):
            raise ApiError("Use a GitHub repository in owner/name format.")
        tag, user = text_field(body, "tag"), text_field(body, "user")
        if (not tag or any(not part or part.startswith(".") or part.endswith(".lock") for part in tag.split("/"))
                or ".." in tag or "@{" in tag or re.search(r"[\x00-\x20\x7f~^:?*\[\\]", tag) or tag.endswith(".")):
            raise ApiError("Enter a valid Git tag.")
        compose_path = text_field(body, "path") or "docker-compose.yml"
        relative(compose_path)
        token = text_field(body, "token", 2048)
        source = {"type": mode, "repo": repo, "tag": tag, "user": user, "path": compose_path}
        current = records(name)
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
    with sqlite3.connect(database_path(storage_path())) as db:
        db.execute("""INSERT INTO stacks (name,source,token) VALUES (?,?,?)
                      ON CONFLICT(name) DO UPDATE SET source=excluded.source, token=excluded.token""",
                   (name, json.dumps(source), saved_token))
    return {"ok": True}


class GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, message, headers, url):
        if urlsplit(url).scheme != "https" or urlsplit(url).netloc != "codeload.github.com":
            raise ApiError("Unexpected GitHub redirect.", 502)
        return Request(url, headers={"User-Agent": "Declarack"})


def github_get(url, token, limit):
    headers = {"User-Agent": "Declarack", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with build_opener(GitHubRedirect()).open(Request(url, headers=headers), timeout=15) as response:
            data = response.read(limit + 1)
    except HTTPError as exc:
        raise ApiError(f"GitHub returned HTTP {exc.code}. Check the repository, tag, and PAT permissions.", 502) from exc
    except (OSError, URLError) as exc:
        raise ApiError("Could not fetch the stack source from GitHub.", 502) from exc
    if len(data) > limit:
        raise ApiError("GitHub response exceeded the size limit.")
    return data


def checkout(source, encrypted, target):
    try:
        token = (feature_cipher() if FEATURE_TARGET.get() else CIPHER).decrypt(encrypted).decode() if encrypted else ""
    except InvalidToken as exc:
        raise ApiError("Re-enter the GitHub PAT for this stack.", 409) from exc
    base = f"https://api.github.com/repos/{source['repo']}"
    ref = quote(source["tag"], safe="/")
    metadata = json.loads(github_get(f"{base}/commits/refs/tags/{ref}", token, 1024 * 1024))
    sha = metadata.get("sha", "")
    if not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ApiError("GitHub did not return a valid commit.", 502)
    archive = github_get(f"{base}/tarball/{sha}", token, ARCHIVE_MAX)
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r|gz") as tar:
            total = 0
            for index, member in enumerate(tar):
                total += member.size
                if total > 64 * 1024 * 1024 or index >= 5000:
                    raise ApiError("GitHub repository exceeds the extraction limit.")
                parts = relative(member.name).parts[1:]
                if not parts or member.isdir():
                    continue
                if not member.isfile():
                    raise ApiError("GitHub stack archives must contain regular files and directories.")
                dest = within(target, Path(*parts))
                dest.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as stream, dest.open("wb") as output:
                    output.write(stream.read())
    except (tarfile.TarError, OSError) as exc:
        raise ApiError("Could not extract the GitHub stack source.", 502) from exc
    return within(target, relative(source["path"])), sha


def read_compose(path):
    try:
        if not path.is_file():
            raise OSError()
        with path.open("rb") as stream:
            content = stream.read(COMPOSE_MAX + 1)
        if len(content) > COMPOSE_MAX:
            raise ApiError("The Compose file exceeds 512 KiB.")
        return content.decode()
    except (OSError, UnicodeError) as exc:
        raise ApiError("Could not read a UTF-8 Compose file at the selected source.") from exc


def run_cli(args, directory=None, content=None):
    # Pass only the runtime variables Docker needs. Keep dashboard credentials out of interpolation.
    env = {"PATH": os.environ["PATH"], "DOCKER_HOST": f"unix://{manager_socket()}", "DOCKER_CONFIG": "/etc/declarack/docker"}
    with tempfile.TemporaryFile() as output:
        try:
            result = subprocess.run(["docker", "stack", *args], cwd=directory, env=env, input=content.encode() if content is not None else b"",
                                    stdout=output, stderr=subprocess.STDOUT, timeout=90, check=False)
        except subprocess.TimeoutExpired as exc:
            raise ApiError("Docker CLI timed out. Inspect the stack before retrying.", 504) from exc
        except OSError as exc:
            raise ApiError("Docker CLI is unavailable.", 502) from exc
        output.seek(max(0, output.tell() - 64 * 1024))
        message = output.read().decode(errors="replace").strip()
    if result.returncode:
        raise ApiError("Docker CLI rejected the operation. Inspect the output and current stack state.", 422, output=message)
    return message


def reviewed_volume_names(stack, content):
    try:
        compose = yaml.load(content, Loader=UniqueKeys)
    except (yaml.YAMLError, ConfigError) as exc:
        raise ApiError("Could not read named volumes from the reviewed Compose file.") from exc
    definitions = compose.get("volumes", {}) if isinstance(compose, dict) else {}
    if not isinstance(definitions, dict):
        return set()
    names = set()
    for key, definition in definitions.items():
        definition = definition or {}
        if not isinstance(definition, dict) or definition.get("external") or not isinstance(key, str):
            continue
        name = f"{stack}_{key}"
        if definition.get("name", name) == name and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{1,127}", name):
            names.add(name)
    return names


def stack_volume_job(node, stack, operation, values):
    binding = {"mount_profile": "docker_socket", "output": "agent_json", "write": operation.endswith("-remove")}
    command = ["python", "-m", "backend.node_agent", operation, json.dumps({"stack": stack, **values})]
    return worker_operation(node, None, None, target=FEATURE_TARGET.get(), binding=binding, command=command)


def scan_stack_volumes(stack, content, selected_nodes=None):
    names = reviewed_volume_names(stack, content)
    if not names:
        return {"items": [], "warnings": []}
    if DEMO:
        items = [{"node": "n2", "nodeName": "worker-01", "name": name, "created": "demo-volume"}
                 for name in sorted(names) if selected_nodes is None or "n2" in selected_nodes]
        return {"items": items, "warnings": []}
    filters = quote(json.dumps({"label": [f"com.docker.stack.namespace={stack}"]}), safe="")
    services = docker("/services?filters=" + filters)
    current_mounts = {mount.get("Source") for service in services
                      for mount in (service["Spec"]["TaskTemplate"].get("ContainerSpec") or {}).get("Mounts") or []
                      if mount.get("Type") == "volume"}
    names &= current_mounts
    service_ids = [service["ID"] for service in services]
    if not names:
        return {"items": [], "warnings": []}
    nodes = [node for node in docker("/nodes") if selected_nodes is None or node["ID"] in selected_nodes]

    def collect(node):
        label = node.get("Description", {}).get("Hostname") or node["ID"]
        try:
            result = stack_volume_job(node["ID"], stack, "stack-volumes", {"names": sorted(names), "service_ids": service_ids})
            return ([{**item, "node": node["ID"], "nodeName": label} for item in result["items"]],
                    [f"{label}: {warning}" for warning in result.get("warnings", [])])
        except ApiError as error:
            return [], [f"{label}: {error.message}"]

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda pair: pair[0].run(collect, pair[1]), [(copy_context(), node) for node in nodes]))
    return {"items": [item for items, _ in results for item in items],
            "warnings": [warning for _, warnings in results for warning in warnings]}


def selected_stack_volumes(stack, content, selection):
    if not isinstance(selection, list) or not 1 <= len(selection) <= 20:
        raise ApiError("Choose between 1 and 20 volumes to clear.")
    fields = ("node", "name", "created")
    if any(not isinstance(item, dict) or any(not isinstance(item.get(key), str) or not 1 <= len(item[key]) <= 128
                                            for key in fields) for item in selection):
        raise ApiError("Invalid volume selection.")
    reviewed = {tuple(item[key] for key in fields) for item in selection}
    latest = scan_stack_volumes(stack, content, {node for node, _, _ in reviewed})
    allowed = {tuple(item[key] for key in fields) for item in latest["items"]}
    if not reviewed <= allowed or latest["warnings"]:
        raise ApiError("A selected volume changed or its node is unavailable. Review the volumes again.", 409)
    grouped = {}
    for node, name, created in sorted(reviewed):
        grouped.setdefault(node, []).append({"name": name, "created": created})
    return grouped


def deploy_stack(name, mode, directory, content, clear=None):
    args = ["deploy", "--detach=true", "--compose-file", "-"]
    if mode == "prune":
        args.append("--prune")
    args.append(name)
    if mode != "replace":
        return run_cli(args, directory, content)

    run_cli(["config", "--compose-file", "-"], directory, content)
    removed = run_cli(["rm", "--detach=false", name])
    for node, items in (clear or {}).items():
        try:
            stack_volume_job(node, name, "stack-volumes-remove", {"items": items})
        except ApiError as error:
            raise ApiError(
                "The old stack was removed. Volume cleanup did not finish and redeploy was skipped. Inspect the selected node volumes before retrying.",
                error.status, output=error.message,
            ) from error
    try:
        deployed = run_cli(args, directory, content)
    except ApiError as error:
        raise ApiError(
            "The old stack was removed. Redeploy did not complete successfully. Inspect the stack before retrying.",
            error.status, **error.details,
        ) from error
    return "\n".join(message for message in (removed, deployed) if message)


@app.post("/api/stacks/<name>/<operation>")
def stack_operation(name, operation, body=None):
    valid_name(name)
    if operation not in ("preview", "validate", "deploy", "remove", "volumes"):
        raise ApiError("Unknown stack operation.", 404)
    manager()
    lock = stack_lock()
    if not lock.acquire(blocking=False):
        raise ApiError("Another stack operation is running.", 409)
    try:
        if operation == "remove":
            if DEMO:
                return {"output": "Demo mode: no changes were sent to Docker."}
            output = run_cli(["rm", "--detach=false", name])
            return {"output": output or "Docker finished processing stack removal."}
        saved = records(name)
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
                target_settings = FEATURE_TARGET.get() or LEGACY_TARGET or {}
                folder = within(Path(target_settings.get("stack_root", STACK_ROOT)).resolve(), relative(source["folder"]))
                compose = within(folder, Path("docker-compose.yml"))
                if not compose.is_file():
                    compose = within(folder, Path("docker-compose.yaml"))
            else:
                compose, sha = checkout(source, encrypted, target)
            content = read_compose(compose)
            if operation == "preview":
                return {"yaml": content, "commit": sha, "digest": hashlib.sha256(content.encode()).hexdigest()}
            if operation == "validate":
                run_cli(["config", "--compose-file", "-"], compose.parent, content)
                return {"output": "Compose validation passed.", "commit": sha}
            body = json_body() if body is None else body
            if hashlib.sha256(content.encode()).hexdigest() != body.get("digest") or sha != body.get("commit"):
                raise ApiError("The source changed. Preview it again before deploying.", 409)
            if operation == "volumes":
                return scan_stack_volumes(name, content)
            mode = body.get("mode", "update")
            if mode not in ("update", "prune", "replace"):
                raise ApiError("Choose update, prune, or replace.")
            selection = body.get("clear_volumes", [])
            if not isinstance(selection, list) or (selection and mode != "replace"):
                raise ApiError("Volume cleanup requires Replace stack.")
            clear = selected_stack_volumes(name, content, selection) if selection else None
            if DEMO:
                return {"output": "Demo mode: no changes were sent to Docker.", "commit": sha}
            output = deploy_stack(name, mode, compose.parent, content, clear)
            with sqlite3.connect(database_path(storage_path())) as db:
                db.execute("UPDATE stacks SET deployed=strftime('%Y-%m-%dT%H:%M:%SZ','now'), commit_sha=? WHERE name=?", (sha, name))
            return {"output": output or "Docker accepted the deployment.", "commit": sha}
    finally:
        lock.release()



def demo_node_operation(node_id, operation, name):
    if node_id not in DEMO_VOLUMES:
        raise ApiError("Unknown demo node.", 404)
    if operation == "metrics":
        sample = int(node_id[1:])
        gib = 1024 ** 3
        return {"sampledAt": node_agent.now(), "cpu": 14.5 + sample * 3.4, "load": [0.42, 0.68, 0.71],
                "memory": {"MemTotal": 16*gib, "MemAvailable": (12-sample)*gib, "SwapTotal": 2*gib, "SwapFree": 2*gib},
                "disk": {"path": "/etc", "total": 120*gib, "available": (98-sample*8)*gib},
                "network": [{"name": "eth0", "rx": 81240*sample, "tx": 45360*sample}], "uptime": 862540,
                "kernel": "6.8.0-52-generic"}
    if operation == "volume-inspect":
        if name not in DEMO_VOLUMES[node_id]:
            raise ApiError("Volume not found.", 404)
        return {"Name": name, "Driver": "local", "Scope": "local", "Labels": {}, "Options": {}}
    with DEMO_VOLUME_LOCK:
        entries = DEMO_VOLUMES[node_id]
        if operation in ("volumes", "volume-sizes"):
            return {"items": [{"name": key, "driver": "local", "scope": "local", "containers": attached,
                               "size_bytes": 125000000 if operation == "volume-sizes" else None,
                               "size_status": "available" if operation == "volume-sizes" else "not_collected",
                               "sampled_at": node_agent.now() if operation == "volume-sizes" else None}
                              for key, attached in sorted(entries.items())], "warnings": []}
        if operation == "volume-create":
            entries.setdefault(name, [])
        else:
            if name not in entries:
                raise ApiError("Volume not found.", 404)
            if entries[name]:
                raise ApiError("Docker reports this volume is in use.", 409)
            del entries[name]
    return {"ok": True}


def worker_spec(node_id, job_name, operation, volume_name, *, target=None, binding=None, command=None):
    target = target or {}
    profile = binding["mount_profile"] if binding else ("host_metrics" if operation == "metrics" else "docker_socket")
    disk_path = target.get("metrics_disk_path", METRICS_DISK_PATH)
    host_metrics = profile == "host_metrics"
    sources = dict(node_agent.METRIC_MOUNTS) if host_metrics else {}
    if profile == "docker_socket":
        sources[target.get("worker_socket", WORKER_SOCKET)] = "/var/run/docker.sock"
    if host_metrics and not Path(disk_path).is_absolute():
        raise ApiError("Set DECLARACK_HOST_DISK_PATH to an absolute node path.", 409)
    if host_metrics:
        sources[disk_path] = "/host-disk"
    env = ["PYTHONDONTWRITEBYTECODE=1"]
    if host_metrics:
        env.append("DECLARACK_HOST_DISK_PATH=" + disk_path)
    mounts = [{"Type": "bind", "Source": source, "Target": target, "ReadOnly": host_metrics,
               **({"BindOptions": {"NonRecursive": True}} if target == "/host-disk" else {})}
              for source, target in sources.items()]
    if profile == 'volume_readonly':
        name = binding.get('volume_name')
        if not isinstance(name, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]*', name):
            raise ApiError('Invalid volume name.')
        mounts.append({'Type': 'volume', 'Source': name, 'Target': '/volume', 'ReadOnly': True,
                       'VolumeOptions': {'NoCopy': True}})
    args = command or ["python", "-m", "backend.node_agent", operation]
    if volume_name:
        args.append(volume_name)
    return {"Name": job_name, "Labels": {AGENT_LABEL: "1", AGENT_TTL: str(int(time.time()) + 180)},
            "TaskTemplate": {
                "ContainerSpec": {"Image": target.get("agent_image", AGENT_IMAGE), "Command": args, "Mounts": mounts, "ReadOnly": True,
                                  "Env": env},
                "Placement": {"Constraints": ["node.id==" + node_id]},
                "RestartPolicy": {"Condition": "none"},
                "LogDriver": {"Name": "json-file", "Options": {"max-size": "1m", "max-file": "1"}},
            },
            "Mode": {"ReplicatedJob": {"MaxConcurrent": 1, "TotalCompletions": 1}}}


def await_worker(job_id, call=None, output="agent_json"):
    call = call or docker
    deadline = time.monotonic() + 45
    query = quote(json.dumps({"service": [job_id]}), safe="")
    while time.monotonic() < deadline:
        tasks = call("/tasks?filters=" + query)
        for task in tasks:
            status = task["Status"]
            if status["State"] == "complete":
                # The log broker can take a moment to make a completed task's output visible.
                try:
                    raw = call(f"/tasks/{task['ID']}/logs?stdout=true&stderr=false", binary=True)
                except ApiError:
                    continue
                if output != "agent_json":
                    return decode_output(log_text(raw).encode(), output)
                if result_line := next((line for line in log_text(raw).splitlines() if line.startswith(node_agent.PREFIX)), None):
                    try:
                        data = json.loads(result_line[len(node_agent.PREFIX):])
                        if "error" in data:
                            raise ApiError(data["error"], data.get("status", 502))
                        return data["result"]
                    except (ValueError, KeyError, TypeError) as exc:
                        raise ApiError("Worker job returned invalid output.", 502) from exc
            elif status["State"] in ("failed", "rejected", "orphaned", "shutdown", "remove"):
                message = status.get("Err") or status.get("Message") or "Unknown error"
                raise ApiError("Worker job failed: " + message, 502)
        time.sleep(1)
    raise ApiError("Worker job timed out or returned no output.", 504)


def worker_operation(node_id, operation, name, *, call=None, target=None, binding=None, command=None):
    call = call or docker
    target = target or {}
    if not target.get("agent_image", AGENT_IMAGE):
        raise ApiError("Set the published Declarack image to enable node jobs.", 409)
    metrics_job = binding["mount_profile"] == "host_metrics" if binding else operation == "metrics"
    if metrics_job and not target.get("host_metrics", HOST_METRICS):
        raise ApiError("Enable host metrics on this target to collect snapshots.", 409)
    node = call("/nodes/" + node_id)
    if node["Spec"]["Availability"] != "active" or node["Status"]["State"] != "ready":
        raise ApiError("This node must be ready and active to run a worker job.", 409)
    if not AGENT_SLOTS.acquire(blocking=False):
        raise ApiError("All node job slots are busy. Try again shortly.", 429)
    job_name = "declarack-node-" + uuid4().hex
    try:
        spec = worker_spec(node_id, job_name, operation, name, target=target, binding=binding, command=command)
        job_id = call("/services/create", "POST", spec)["ID"]
        return await_worker(job_id, call, binding.get("output", "json") if binding else "agent_json")
    except (ApiError, OperationError) as error:
        write = binding.get("write", False) if binding else operation in ("volume-create", "volume-remove")
        if write and error.status >= 500:
            raise ApiError(str(error) + " The outcome may be unknown. Refresh the node before retrying.", error.status) from error
        raise
    finally:
        try:
            call("/services/" + job_name, "DELETE")
        except ApiError as error:
            if error.status != 404:
                app.logger.warning("Could not remove node job %s: %s", job_name, error.message)
        finally:
            AGENT_SLOTS.release()


def configured_worker(call, target, node_id, binding, command):
    try:
        return worker_operation(node_id, None, None, call=call, target=target, binding=binding, command=command)
    except ApiError as error:
        raise OperationError(error.message, error.status) from error


def cleanup_workers(target, stop):
    queries = [quote(json.dumps({"label": [label + "=1"]}), safe="") for label in (AGENT_LABEL, LEGACY_WORKER_LABEL)]
    while not stop.is_set():
        try:
            socket_path = docker_socket(target)
            if stop.is_set():
                return
            for query in queries:
                for service in docker("/services?filters=" + query, socket_path=socket_path):
                    expiry = worker_expiry(service["Spec"].get("Labels", {}))
                    if expiry.isdecimal() and int(expiry) < time.time():
                        docker("/services/" + service["ID"], "DELETE", socket_path=socket_path)
                for network in docker("/networks?filters=" + query, socket_path=socket_path):
                    expiry = worker_expiry(network.get("Labels", {}))
                    if expiry.isdecimal() and int(expiry) < time.time():
                        try:
                            docker("/networks/" + network["Id"], "DELETE", socket_path=socket_path)
                        except ApiError:
                            pass
        except (ApiError, OperationError):
            pass
        stop.wait(60)


@app.post("/api/node-jobs/<node_id>/<operation>")
def node_job(node_id, operation):
    if operation not in node_agent.VOLUME_OPS | {"metrics"}:
        raise ApiError("Unknown node job operation.", 404)
    if not DEMO and not RESOURCE_ID.fullmatch(node_id):
        raise ApiError("Invalid node ID.")
    name = valid_name(json_body().get("name")) if operation in ("volume-create", "volume-remove") else None
    manager()
    if DEMO:
        return demo_node_operation(node_id, operation, name)
    return worker_operation(node_id, operation, name)

CLEANUP_SOCKETS = {}
CLEANUP_LOCK = threading.Lock()


def ensure_cleanup(dashboard):
    desired = {}
    tunnels = set()
    if dashboard:
        for settings, target, provider, _ in dashboard.targets.values():
            if settings["connection"] == "http" and getattr(target, "ssh_tunnel", None):
                tunnels.add(target.ssh_tunnel)
            if settings["connection"] != "docker_socket":
                continue
            key = target.get("ssh_tunnel") or target["socket"]
            if isinstance(key, TunnelSpec):
                tunnels.add(key)
            if provider == "docker_swarm" and settings.get("agent_image"):
                desired[key] = target
    elif AGENT_IMAGE and not DEMO:
        desired[SOCKET] = {"socket": SOCKET}
    with CLEANUP_LOCK:
        for key in CLEANUP_SOCKETS.keys() - desired.keys():
            CLEANUP_SOCKETS.pop(key).set()
        pool.retain(tunnels)
        for key in desired.keys() - CLEANUP_SOCKETS.keys():
            stop = threading.Event()
            CLEANUP_SOCKETS[key] = stop
            threading.Thread(target=cleanup_workers, args=(desired[key], stop), daemon=True).start()


def setup_settings(path):
    store = setting("DECLARACK_CONFIG_STORE", "file")
    if Path(path).is_dir():
        if store != "file":
            raise ConfigError("Folder configuration currently uses file storage; GitHub/Swarm settings stores require a single file.")
        return FolderSettings(path, writable=setting("DECLARACK_CONFIG_EDIT") == "1")
    if store == "file":
        return FileSettings(path, setting("DECLARACK_CONFIG_EDIT") == "1")
    if store == "swarm":
        socket_path = setting("DECLARACK_CONFIG_SOCKET", SOCKET)
        service = setting("DECLARACK_CONFIG_SERVICE")
        if not service:
            raise ConfigError("Set DECLARACK_CONFIG_SERVICE to the dashboard's Swarm service.")
        call = lambda route, method="GET", body=None: docker(route, method, body, socket_path=socket_path)
        return SwarmSettings(path, call, service, setting("DECLARACK_CONFIG_MOUNT", path))
    if store == "git":
        secret = setting("DECLARACK_CONFIG_GIT_TOKEN_FILE")
        return GitHubSettings(path, setting("DECLARACK_CONFIG_GIT_REPO", ""),
                              setting("DECLARACK_CONFIG_GIT_BRANCH", "main"),
                              setting("DECLARACK_CONFIG_GIT_PATH", "dashboard.yaml"),
                              read_credential(secret) if secret else None)
    raise ConfigError("Choose file, swarm, or git config storage.")


def swarm_feature(target, operation, values):
    with feature_target(target):
        if operation == "overview":
            if DEMO:
                services, nodes, tasks = demo_docker("/services"), demo_docker("/nodes"), demo_docker("/tasks")
            else:
                manager()
                services, nodes, tasks = docker("/services?status=true"), docker("/nodes"), docker("/tasks")
            services = [item for item in services if not is_worker(item["Spec"].get("Labels"))]
            service_names = {item["ID"]: item["Spec"]["Name"] for item in services}
            node_names = {item["ID"]: item.get("Description", {}).get("Hostname") or item["ID"] for item in nodes}
            status_rows = sorted((task for task in tasks if task["ServiceID"] in service_names),
                                 key=lambda task: task["Status"].get("Timestamp", ""), reverse=True)[:5]
            service_statuses = [item.get("ServiceStatus") or {} for item in services]
            return {"services": len(services), "nodes": len(nodes),
                    "stacks": len({name for item in services if (name := (item["Spec"].get("Labels") or {}).get("com.docker.stack.namespace"))}),
                    "running": sum(task["Status"]["State"] == "running" and task["ServiceID"] in service_names for task in tasks),
                    "workloads": [{"id": item["ID"], "name": item["Spec"]["Name"],
                                   "running": (item.get("ServiceStatus") or {}).get("RunningTasks"),
                                   "desired": (item.get("ServiceStatus") or {}).get("DesiredTasks")}
                                  for item in services[:5]],
                    "behind": sum(item.get("RunningTasks", 0) < item.get("DesiredTasks", 0) for item in service_statuses),
                    "ready": sum(item["Status"]["State"] == "ready" for item in nodes),
                    "recent_tasks": [{"id": task["ID"], "service": service_names[task["ServiceID"]],
                                      "node": node_names.get(task.get("NodeID"), "Unassigned"),
                                      "state": task["Status"]["State"], "desired": task["DesiredState"]}
                                     for task in status_rows],
                    "members": [{"id": item["ID"], "name": item.get("Description", {}).get("Hostname") or item["ID"],
                                 "role": item["Spec"]["Role"], "state": item["Status"]["State"]} for item in nodes[:5]]}
        if operation in ("services.containers", "stacks.resources"):
            from backend.adapters.swarm.inventory import service_containers, stack_resources
            call = demo_docker if DEMO else docker
            if not DEMO:
                manager()
            return service_containers(call, values["id"]) if operation == "services.containers" else stack_resources(call, valid_name(values["name"]))
        if operation == "networks.inspect":
            return network_detail(values["id"], call=demo_docker if DEMO else docker)
        if operation in ("stacks.list", "stacks.inspect"):
            saved = {item["name"]: item for item in stack_sources()["items"]}
            if DEMO:
                deployed = {"edge", "frontend", "backend"}
            else:
                manager()
                deployed = {stack for service in docker("/services")
                            if (stack := (service["Spec"].get("Labels") or {}).get("com.docker.stack.namespace"))}
            if operation == "stacks.inspect":
                name = valid_name(values["name"])
                return {**saved.get(name, {"name": name}), "running": name in deployed, "saved": name in saved}
            return {"items": [{**saved.get(name, {"name": name}), "running": name in deployed}
                              for name in sorted(deployed | saved.keys())]}
        if operation == "stacks.save":
            return save_stack(values["name"], values)
        if operation.startswith("stacks."):
            return stack_operation(values["name"], operation.partition(".")[2], values)
        kind, _, action = operation.partition(".")
        if action == "list":
            return resources(kind)
        if action == "create":
            return resources(kind, values)[0]
        if action == "remove":
            return resource(kind, values["id"], remove=True)
        if action == "inspect":
            item = next((entry for entry in resources(kind)["items"] if entry["id"] == values["id"]), None)
            if not item:
                raise ApiError("Resource not found.", 404)
            return {**item, **(resource(kind, values["id"], remove=False) if kind == "configs" else {})}
        raise ApiError("Unknown workflow operation.", 404)


def load_dashboard(path=None, adapter_directory=None):
    roots = [Path(__file__).resolve().parent / "adapters", Path(adapter_directory or "/etc/declarack/adapters")]
    services = {"demo_mode": DEMO, "agent_image": AGENT_IMAGE, "docker_request": docker, "agent_run": node_agent.run, "swarm_exec": configured_worker,
                "operation_runs": operation_runs, "docker_update": apply_docker_update, "docker_log_text": log_text, "swarm_feature": swarm_feature}
    if DEMO:
        def demo_worker(call, target, node_id, binding, command):
            operation, *args = command[3:]
            return demo_node_operation(f"n{int(node_id)}", operation, args[0] if args else None)
        services.update(docker_request=demo_docker, swarm_exec=demo_worker)
    if path:
        config = configuration_snapshot(path)["config"]
    else:
        try:
            swarm = DEMO or bool(docker("/info").get("Swarm", {}).get("ControlAvailable"))
        except ApiError:
            swarm = True
        features = ["overview", "services", "nodes", "stacks", "tasks", "configs", "secrets", "volumes", "host_metrics",
                    "networks", "containers"] if swarm else ["compose", "containers", "networks", "volumes", "images", "disk_usage"]
        config = {"targets": {"local": {"connection": "docker_socket", "socket": SOCKET, "swarm": swarm,
                  "features": features, "label": "Production Swarm" if DEMO else "Local Docker",
                  "agent_image": AGENT_IMAGE, "host_metrics": HOST_METRICS}}}
        if swarm:
            config["legacy_workspace"] = "local"
    return Dashboard(config, discover(roots, services))


if __name__ == "__main__":
    config_path = setting("DECLARACK_CONFIG")
    if config_path:
        if DEMO:
            raise SystemExit("Use demo mode or configured targets in separate processes.")
        try:
            DASHBOARD = load_dashboard(config_path, setting("DECLARACK_ADAPTER_DIR"))
            SETTINGS = setup_settings(config_path)
        except ConfigError as error:
            raise SystemExit(str(error)) from error
        PASSWORD = DASHBOARD.password or PASSWORD
        USERNAME = DASHBOARD.username
        if DASHBOARD.legacy_workspace:
            LEGACY_TARGET = DASHBOARD.targets[DASHBOARD.legacy_workspace][1]
            target = LEGACY_TARGET
            AGENT_IMAGE = target.get("agent_image", "")
            HOST_METRICS = target.get("host_metrics", False)
            WORKER_SOCKET = target.get("worker_socket", WORKER_SOCKET)
            METRICS_DISK_PATH = target.get("metrics_disk_path", METRICS_DISK_PATH)
    if not DEMO and not PASSWORD:
        raise SystemExit("Set DECLARACK_PASSWORD or run with DECLARACK_MODE=demo.")
    if DASHBOARD is None:
        CIPHER = init()
        DASHBOARD = load_dashboard()
        LEGACY_TARGET = DASHBOARD.targets["local"][1]
    elif DASHBOARD.legacy_workspace:
        CIPHER = init()
    ensure_cleanup(DASHBOARD)
    check_engine().start()
    serve(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8080")),
          threads=6, max_request_body_size=1024 * 1024)

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from flask import Flask, g, jsonify, request, send_from_directory
from sqlalchemy.exc import SQLAlchemyError

from backend.adapter_registry import discover
from backend.adapters.docker import runtime
from backend.api_support import ApiError, json_body
from backend.compatibility import LEGACY_ACTION_HEADER, setting
from backend.configuration.managed import DatabaseSettings, local_settings
from backend.configuration.routes import editor_routes
from backend.configuration_loader import configuration_snapshot
from backend.configuration_store import (
    FileSettings,
    FolderSettings,
    GitHubSettings,
    SwarmSettings,
)
from backend.configuration_types import read_credential
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError
from backend.runtime_settings import data_directory
from backend.storage import get_storage

DATA = data_directory()
from backend.ssh_transport import isolated_tunnels

DEMO = setting("DECLARACK_MODE") == "demo"
ACCOUNTS = None
DASHBOARD = None
SETTINGS = None
SOCKET = os.environ.get("DOCKER_SOCKET", "/var/run/docker.sock")
WEB = Path(__file__).resolve().parents[1] / "frontend" / "dist"
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
app.register_blueprint(runtime.app)


from backend.auth.http import install_auth
from backend.auth.store import Accounts


def accounts():
    if ACCOUNTS is None:
        raise ApiError("Authentication is not initialized.", 503)
    return ACCOUNTS


CONFIGURATION_RELOAD_LOCK = threading.RLock()
def permission_write_lock():
    from contextlib import nullcontext

    from backend.storage.locks import advisory_lock
    return advisory_lock(ACCOUNTS.storage, 'authorization-policy') if ACCOUNTS is not None else nullcontext()


def authorization_dashboard():
    # Multiple controllers must not authorize against a stale active policy.
    revision = getattr(DASHBOARD, 'configuration_revision', None)
    if revision and isinstance(SETTINGS, DatabaseSettings) and SETTINGS.state()['active'] != revision:
        raise ApiError('Active configuration changed on another controller. Restart this controller to load it.', 503)
    return DASHBOARD


install_auth(app, accounts, lambda: DEMO, authorization_dashboard, CONFIGURATION_RELOAD_LOCK)


@app.before_request
def authorize():
    if DASHBOARD is not None and request.path.startswith("/api/") and not request.path.startswith("/api/v1/"):
        raise ApiError("Use operations configured for this dashboard.", 404)
    if request.path == "/mcp":
        return  # MCP has a separate bearer-only, same-origin boundary.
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


@app.errorhandler(SQLAlchemyError)
def database_unavailable(error):
    app.logger.error('Database storage error: %s',type(error).__name__)
    return jsonify(error='Database operation failed. Check storage connectivity and server logs.'),503


@app.get("/api/v1/targets")
def configured_targets():
    from flask import g
    if DASHBOARD is None: return {'targets': [], 'legacy': True}
    return DASHBOARD.policy.public({**DASHBOARD.public(), 'settings': SETTINGS is not None}, g.auth['user'])


@app.route("/api/v1/settings", methods=["GET", "PUT"])
def dashboard_settings():
    global DASHBOARD
    if SETTINGS is None:
        raise ApiError("No configuration file is available.", 404)
    if request.method == "GET":
        return {**SETTINGS.read(), "source_path": SETTINGS.path.name, "reloadable": local_settings(SETTINGS)}
    body = json_body()
    with CONFIGURATION_RELOAD_LOCK:
        DASHBOARD, result = SETTINGS.write(body.get("yaml"), body.get("revision"), DASHBOARD)
        runtime.lifecycle.ensure_cleanup(DASHBOARD)
    return {**result, "reloadable": local_settings(SETTINGS)}



# Editor routes read the host's current state after each reload, not a stale copy.

app.register_blueprint(editor_routes(lambda: SETTINGS, lambda: DASHBOARD, CONFIGURATION_RELOAD_LOCK, lambda: DATA))


@app.post("/api/v1/settings/reload")
def reload_settings():
    return activate_settings(json_body())


def activate_settings(body):
    global DASHBOARD
    if not local_settings(SETTINGS):
        raise ApiError("Reload is available for local file/folder configuration only.", 409)
    with CONFIGURATION_RELOAD_LOCK, permission_write_lock():
        try:
            snapshot = SETTINGS.read() if isinstance(SETTINGS,DatabaseSettings) else configuration_snapshot(SETTINGS.path)
            if body.get("revision") != snapshot["revision"]:
                raise OperationError("Configuration changed since it was displayed. Refresh and review the saved configuration before activating.", 409)
            candidate = Dashboard(snapshot["config"], DASHBOARD.registry)
            if candidate.auth_config != DASHBOARD.auth_config:
                raise OperationError("Authentication changes require restarting Declarack.", 409)
            # Detect an external edit during validation before applying the candidate.
            if (SETTINGS.read() if isinstance(SETTINGS,DatabaseSettings) else configuration_snapshot(SETTINGS.path))["revision"] != snapshot["revision"]:
                raise OperationError("The source configuration changed during validation. Retry reload.", 409)
        except ConfigError as error:
            raise OperationError(str(error)) from error
        if ACCOUNTS is not None: ACCOUNTS.validate_policy(candidate.policy)
        if isinstance(SETTINGS,DatabaseSettings):SETTINGS.activate(snapshot["revision"])
        candidate.configuration_revision = SETTINGS.active()["revision"] if isinstance(SETTINGS, DatabaseSettings) else None
        DASHBOARD = candidate
        runtime.lifecycle.ensure_cleanup(DASHBOARD)
        return {"ok": True, "revision": snapshot["revision"], "message": "Configuration activated." if isinstance(SETTINGS,DatabaseSettings) else "Configuration reloaded."}


from backend.mcp.routes import install_mcp

install_mcp(app, accounts, authorization_dashboard, lambda: SETTINGS, lambda: DATA,
            CONFIGURATION_RELOAD_LOCK, activate_settings, lambda: DEMO, lambda: operation_runs())


@app.post('/api/v1/settings/import/<action>')
def import_configuration(action):
    global DASHBOARD
    if action not in ('review','activate') or not isinstance(SETTINGS,DatabaseSettings):
        raise ApiError('Configuration import is unavailable.',404)
    body=json_body()
    with CONFIGURATION_RELOAD_LOCK, permission_write_lock():
        review,candidate=SETTINGS.review_import(body.get('revision'),DASHBOARD)
        if action=='review':return review
        if body.get('digest')!=review['digest']:raise OperationError('Review this import again before activation.',409)
        if review['warnings']:raise OperationError('This import requires a restart. Use DECLARACK_CONFIG_FORCE_LOAD=1.',409)
        if ACCOUNTS is not None: ACCOUNTS.validate_policy(candidate.policy)
        SETTINGS.import_source(expected_revision=body.get('revision'),expected_source_revision=review['source_revision'])
        candidate.configuration_revision = SETTINGS.active()['revision']
        DASHBOARD=candidate
        runtime.lifecycle.ensure_cleanup(DASHBOARD)
        return {'ok':True,'message':'Configuration imported and activated from files.','revision':SETTINGS.read()['revision']}


@app.get('/api/v1/settings/export')
def export_configuration():
    if SETTINGS is None:raise ApiError('Configuration is unavailable.',404)
    value=SETTINGS.read()
    return {'files':value.get('files') or [{'path':SETTINGS.path.name,'yaml':value['yaml']}], 'revision':value['revision']}


@app.post('/api/v1/settings/publish')
def publish_configuration():
    if not isinstance(SETTINGS,DatabaseSettings):raise ApiError('Database configuration is unavailable.',409)
    with CONFIGURATION_RELOAD_LOCK:return SETTINGS.publish(json_body().get('revision'),DASHBOARD)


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


@app.post('/api/v1/targets/<target_id>/views/<feature_id>/bulk/<action>')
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


NOTIFICATION_ENGINE = None
NOTIFICATION_ENGINE_LOCK = threading.Lock()
CHECK_ENGINE = None
CHECK_ENGINE_LOCK = threading.Lock()


def notification_engine():
    global NOTIFICATION_ENGINE
    from backend.notifications import NotificationEngine
    with NOTIFICATION_ENGINE_LOCK:
        if NOTIFICATION_ENGINE is None:
            NOTIFICATION_ENGINE = NotificationEngine(DATA, lambda: DASHBOARD)
    return NOTIFICATION_ENGINE


@app.get("/api/v1/notifications")
def notification_status():
    return notification_engine().status()


@app.post("/api/v1/notifications/preview")
def notification_preview():
    from backend.notification_templates import preview
    return preview(json_body(), DASHBOARD)


@app.post("/api/v1/notifications/<destination>/test")
def notification_test(destination):
    return notification_engine().test(destination)


def check_engine():
    global CHECK_ENGINE
    from backend.checks import CheckEngine
    with CHECK_ENGINE_LOCK:
        if CHECK_ENGINE is None:
            CHECK_ENGINE = CheckEngine(DATA, lambda: DASHBOARD, notifications=notification_engine())
    return CHECK_ENGINE


@app.post("/api/v1/batches/<batch_id>/run")
def run_batch(batch_id):
    from backend.batches import run
    return run(DASHBOARD, batch_id, json_body())


@app.get("/api/v1/checks")
def checks_status():
    result = check_engine().status()
    return DASHBOARD.policy.anonymous.check_status(result) if g.auth.get("anonymous") else result


@app.get("/api/v1/checks/<check_id>")
def check_details(check_id):
    result = check_engine().status(check_id)
    return DASHBOARD.policy.anonymous.check_status(result) if g.auth.get("anonymous") else result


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
                diagnostic = preview.probe(target_id)
            return {**result, "ok": True, "message": diagnostic.get("message", "Connection passed.")}
        except Exception as error:
            return {**result, "ok": False, "message": str(error) or "Connection failed."}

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
        call = lambda route, method="GET", body=None: runtime.client.request(route, method, body, socket_path=socket_path)
        return SwarmSettings(path, call, service, setting("DECLARACK_CONFIG_MOUNT", path))
    if store == "git":
        secret = setting("DECLARACK_CONFIG_GIT_TOKEN_FILE")
        return GitHubSettings(path, setting("DECLARACK_CONFIG_GIT_REPO", ""),
                              setting("DECLARACK_CONFIG_GIT_BRANCH", "main"),
                              setting("DECLARACK_CONFIG_GIT_PATH", "dashboard.yaml"),
                              read_credential(secret) if secret else None)
    raise ConfigError("Choose file, swarm, or git config storage.")


def load_dashboard(path=None, adapter_directory=None):
    roots = [Path(__file__).resolve().parent / "adapters", Path(adapter_directory or "/etc/declarack/adapters")]
    runtime.context.demo = DEMO
    services = runtime.execution_services(operation_runs)
    if path:
        config = configuration_snapshot(path)["config"]
    else:
        config = runtime.default_configuration()
    return Dashboard(config, discover(roots, services))


def initialize_configuration(path=None, adapter_directory=None):
    roots=[Path(__file__).resolve().parent/'adapters',Path(adapter_directory or '/etc/declarack/adapters')]
    runtime.context.demo=DEMO
    registry=discover(roots,runtime.execution_services(operation_runs))
    for name in ('DECLARACK_CONFIG_FORCE_LOAD','DECLARACK_CONFIG_WRITE_BACK','DECLARACK_CONFIG_EDIT'):
        if setting(name) not in (None,'0','1'):raise ConfigError(name+' must be 0 or 1.')
    if not path and (setting('DECLARACK_CONFIG_FORCE_LOAD')=='1' or setting('DECLARACK_CONFIG_WRITE_BACK')=='1'):
        raise ConfigError('Set DECLARACK_CONFIG to an existing file/folder when enabling FORCE_LOAD or WRITE_BACK.')
    storage=get_storage(DATA)
    populated=storage.documents('framework.configuration').get('state') is not None
    seed=runtime.default_configuration() if not populated and not path else None
    source=setup_settings(path) if path else FileSettings('/etc/declarack/config.yaml',True)
    settings=DatabaseSettings(source,storage,registry,force=setting('DECLARACK_CONFIG_FORCE_LOAD')=='1',
        write_back=setting('DECLARACK_CONFIG_WRITE_BACK')=='1',editable=setting('DECLARACK_CONFIG_EDIT','1')=='1',seed=seed)
    snapshot=settings.active()
    dashboard=Dashboard(snapshot['config'],registry)
    dashboard.configuration_revision=snapshot['revision']
    return dashboard,settings


if __name__ == "__main__":
    config_path = setting("DECLARACK_CONFIG")
    if config_path and DEMO:raise SystemExit("Use demo mode or configured targets in separate processes.")
    try:
        DASHBOARD,SETTINGS=initialize_configuration(config_path,setting('DECLARACK_ADAPTER_DIR'))
    except (ConfigError,OperationError) as error:
        raise SystemExit(str(error)) from error
    if not DEMO:
        ACCOUNTS = Accounts(get_storage(DATA), DASHBOARD.auth_config.get("session_hours", 8))
        def initial_administrator():
            if DASHBOARD.auth_config.get("bootstrap_credential"):
                identifier = DASHBOARD.auth_config["bootstrap_credential"]
                return DASHBOARD.credentials.get(identifier, "basic")["username"], DASHBOARD.credentials.secret(identifier, "password")
            source = setting("DECLARACK_PASSWORD_FILE")
            if source and setting("DECLARACK_PASSWORD"):
                raise ConfigError("Choose DECLARACK_PASSWORD_FILE or DECLARACK_PASSWORD.")
            return setting("DECLARACK_ADMIN_USERNAME", "admin"), read_credential(source) if source else setting("DECLARACK_PASSWORD")
        try:
            ACCOUNTS.bootstrap(initial_administrator)
        except (ConfigError, OperationError) as error:
            raise SystemExit(str(error)) from error
    runtime.lifecycle.ensure_cleanup(DASHBOARD)
    engine = check_engine()
    notification_engine().start()
    engine.start()
    git_deployments = None
    if not DEMO:
        from backend.adapters.docker.compose import Compose
        from backend.adapters.docker.git_deployments import GitDeployments

        git_deployments = GitDeployments(
            lambda: DASHBOARD, get_storage(DATA), operation_runs, runtime.stacks,
            Compose(runtime.execution_services(operation_runs)),
        )
        git_deployments.start()
    from backend.serving import serve_application
    try:
        serve_application(app, DATA)
    finally:
        if git_deployments:
            git_deployments.close()
        engine.close()
        notification_engine().close()

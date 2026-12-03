import http.client
import json
import socket
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPHandler,
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
)

from backend.adapters_support import (
    decode_output,
    request_body,
    request_path,
    validate_request,
)
from backend.credentials import catalog
from backend.errors import ConfigError, OperationError
from backend.ssh_transport import TCPTunnelSpec, current_pool


@dataclass(frozen=True)
class HTTPTarget:
    base: str
    authorization: str | None
    ssh_tunnel: TCPTunnelSpec | None = None
    max_response_mib: int = 2


class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, path, **kwargs):
        super().__init__(host, **kwargs)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        try:
            self.sock.connect(self.path)
        except BaseException:
            self.sock.close()
            raise


class UnixHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, path, **kwargs):
        super().__init__(host, **kwargs)
        self.path = path

    def connect(self):
        raw = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        raw.settimeout(self.timeout)
        try:
            raw.connect(self.path)
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def opener(target):
    if not target.ssh_tunnel:
        return build_opener(NoRedirect())
    path = current_pool.get().socket(target.ssh_tunnel)

    class HTTPOverSSH(HTTPHandler):
        def http_open(self, request):
            return self.do_open(lambda host, **kwargs: UnixHTTPConnection(host, path, **kwargs), request)

    class HTTPSOverSSH(HTTPSHandler):
        def https_open(self, request):
            return self.do_open(lambda host, **kwargs: UnixHTTPSConnection(host, path, **kwargs), request, context=self._context)

    return build_opener(ProxyHandler({}), HTTPOverSSH(), HTTPSOverSSH(), NoRedirect())


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, message, headers, newurl):
        return None


def prepare(settings):
    limit = settings.get("max_response_mib", 2)
    if type(limit) is not int or not 1 <= limit <= 64:
        raise ConfigError("HTTP max_response_mib must be an integer from 1 to 64.")
    origin = settings.get("base_url")
    if not isinstance(origin, str) or any(character.isspace() for character in origin):
        raise ConfigError("HTTP target requires a valid base_url.")
    url = urlsplit(origin)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ConfigError("Invalid HTTP target base_url.")
    try:
        destination_port = url.port or (443 if url.scheme == "https" else 80)
    except ValueError as error:
        raise ConfigError("Invalid HTTP target port.") from error
    if 'bearer_token_file' in settings:raise ConfigError('Use credential: <profile-id> instead of bearer_token_file.')
    token=None
    if settings.get('credential'):
        profile=catalog(settings).get(settings['credential'],('token','basic'))
        if not catalog(settings).allows_host(settings['credential'],url.hostname,destination_port):raise ConfigError('HTTP credential host does not match the origin.')
        if profile['type']=='token':
            token='Bearer '+catalog(settings).secret(settings['credential'],'token').strip()
            if '\r' in token or '\n' in token:raise ConfigError('Bearer token must be one line.')
        else:
            import base64
            if ':' in profile['username']:raise ConfigError('HTTP Basic username cannot contain a colon.')
            token='Basic '+base64.b64encode((profile['username']+':'+catalog(settings).secret(settings['credential'],'password')).encode()).decode()
    if token and url.scheme != "https":
        raise ConfigError("Use HTTPS with an HTTP bearer credential.")
    tunnel = TCPTunnelSpec.from_settings({**settings["ssh_tunnel"], "_credentials": settings.get("_credentials") or settings["ssh_tunnel"].get("_credentials")}, remote_host=url.hostname, remote_port=destination_port) if "ssh_tunnel" in settings else None
    return HTTPTarget(origin.rstrip("/"), token, tunnel, limit)


def execute(target, binding, inputs):
    base, token = target.base, target.authorization
    max_output = target.max_response_mib * 1024 * 1024
    headers = {"Accept": "application/json", "User-Agent": "Declarack"}
    body = request_body(binding, inputs)
    if body is not None:
        body = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = token
    request = Request(base + request_path(binding, inputs), headers=headers, data=body, method=binding.get("method", "GET"))
    try:
        with opener(target).open(request, timeout=15) as response:
            raw = response.read(max_output + 1)
    except HTTPError as exc:
        code = exc.code
        exc.close()
        raise OperationError(f"Upstream returned HTTP {code}.", 502) from exc
    except (URLError, OSError) as exc:
        raise OperationError("Could not reach the configured upstream API.", 502) from exc
    if len(raw) > max_output:
        raise OperationError(f"Upstream result exceeds the configured {target.max_response_mib} MiB response limit (max_response_mib).", 502)
    return decode_output(raw, binding.get("output", "json")) if raw else None


def probe(target):
    base, token = target.base, target.authorization
    headers = {"Authorization": "Bearer " + token} if token else {}
    try:
        with opener(target).open(Request(base, method="HEAD", headers=headers), timeout=10):
            pass
    except HTTPError as exc:
        exc.close()
        if exc.code in (401, 403) or exc.code >= 500:
            raise OperationError(f"Upstream connection test returned HTTP {exc.code}.", 502) from exc
    except (URLError, OSError) as exc:
        raise OperationError("Could not reach the configured upstream API.", 502) from exc


def register(registry, services):
    registry.connection("http", prepare, lambda target: "http", probe)
    registry.executor("http.request", "http", validate_request, execute)

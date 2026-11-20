import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from backend.adapters_support import MAX_OUTPUT, decode_output, request_body, request_path, validate_request
from backend.dashboard_core import ConfigError, OperationError, read_credential


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, message, headers, newurl):
        return None


def prepare(settings):
    origin = settings.get("base_url")
    if not isinstance(origin, str) or any(character.isspace() for character in origin):
        raise ConfigError("HTTP target requires a valid base_url.")
    url = urlsplit(origin)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ConfigError("Invalid HTTP target base_url.")
    token = read_credential(settings["bearer_token_file"]) if settings.get("bearer_token_file") else None
    if token and url.scheme != "https":
        raise ConfigError("Use HTTPS with an HTTP bearer credential.")
    return origin.rstrip("/"), token


def execute(target, binding, inputs):
    base, token = target
    headers = {"Accept": "application/json", "User-Agent": "Declarack"}
    body = request_body(binding, inputs)
    if body is not None:
        body = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    request = Request(base + request_path(binding, inputs), headers=headers, data=body, method=binding.get("method", "GET"))
    try:
        with build_opener(NoRedirect()).open(request, timeout=15) as response:
            raw = response.read(MAX_OUTPUT + 1)
    except HTTPError as exc:
        raise OperationError(f"Upstream returned HTTP {exc.code}.", 502) from exc
    except (URLError, OSError) as exc:
        raise OperationError("Could not reach the configured upstream API.", 502) from exc
    if len(raw) > MAX_OUTPUT:
        raise OperationError("Upstream result exceeds 2 MiB.", 502)
    return decode_output(raw, binding.get("output", "json")) if raw else None


def probe(target):
    base, token = target
    headers = {"Authorization": "Bearer " + token} if token else {}
    try:
        with build_opener(NoRedirect()).open(Request(base, method="HEAD", headers=headers), timeout=10):
            pass
    except HTTPError as exc:
        if exc.code in (401, 403) or exc.code >= 500:
            raise OperationError(f"Upstream connection test returned HTTP {exc.code}.", 502) from exc
    except (URLError, OSError) as exc:
        raise OperationError("Could not reach the configured upstream API.", 502) from exc


def register(registry, services):
    registry.connection("http", prepare, lambda target: "http", probe)
    registry.executor("http.request", "http", validate_request, execute)

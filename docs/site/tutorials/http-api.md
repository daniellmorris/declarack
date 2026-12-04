# Your first Declarack API call

This tutorial calls **Declarack itself**, rather than building an interface to an
upstream API. It signs in, lists permitted targets, runs a configured inventory
read, and signs out. Python 3 and its standard library are sufficient.

## Prerequisites

Use a running Declarack server with a local user account and the
[runnable training API configuration](../examples/tutorial-api/README.md).
The training API and Declarack controller must both be running. That configuration
enables target `training` and read operation `tutorial.apps.list`; these are example
IDs, not globally available operations. The account needs that target/operation
grant. Set the base URL to the Declarack port, not the upstream training API port.

For another installation, replace the target and operation IDs and supply the
operation's typed arguments. Do not guess a Docker write just to test connectivity.

## Sign in, discover and read

Save this example as `first_call.py`, then run `python3 first_call.py`. It prompts
for the server, username and password; the cookie stays in memory. For remote
servers, use HTTPS with a valid certificate.

```python
import getpass
import http.cookiejar
import json
import urllib.error
import urllib.parse
import urllib.request

base = input("Declarack URL [http://127.0.0.1:9080]: ").strip().rstrip("/")
base = base or "http://127.0.0.1:9080"
username = input("Username [admin]: ").strip() or "admin"
password = getpass.getpass("Password: ")
client = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)
csrf = None


def request(path, body=None):
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers.update({"Content-Type": "application/json", "X-Declarack-Action": "1"})
        if csrf:
            headers["X-Declarack-CSRF"] = csrf
    req = urllib.request.Request(base + path, data=data, headers=headers)
    try:
        with client.open(req, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(
            f"HTTP {error.code}: {error.read().decode(errors='replace')}"
        ) from error


session = request("/api/v1/auth/login", {"username": username, "password": password})
csrf = session["csrf_token"]
try:
    discovery = request("/api/v1/targets")
    print("Visible targets:", [target["id"] for target in discovery["targets"]])
    target = urllib.parse.quote("training", safe="")
    operation = urllib.parse.quote("tutorial.apps.list", safe="")
    result = request(f"/api/v1/targets/{target}/operations/{operation}/run", {})
    print(json.dumps(result["result"], indent=2))
finally:
    request("/api/v1/auth/logout", {})
```

The login sets a `declarack_session` cookie and returns `csrf_token`. The opener
retains the cookie for subsequent calls. Discovery uses GET; the inventory read
uses POST with **both** headers, even though the operation only reads data.

For the training configuration, `result` contains its application inventory. There
is no universal list-response schema: consult the selected operation's contract.
To inspect the example application instead, call `tutorial.apps.inspect` with
`{"id": "api"}`. Arguments go directly in the request body.

## Troubleshoot a call

| Result | Check |
| --- | --- |
| 401 | Sign in again; the session may have expired or been revoked |
| 403 | Cookie, action/CSRF headers, and the account's operation grants |
| 404 | Correct Declarack origin, configured target ID and enabled operation ID |
| 400 | Required operation input names, types and values |
| 409 | Operation-specific confirmation/review or a stale revision/digest |
| 502 | Upstream reachability, target credentials and adapter prerequisites |

Do not automatically retry writes after timeouts. For asynchronous operations,
inspect the returned run ID and poll its status instead. See the
[HTTP API reference](../docs/API.md) for tracked runs, configuration edits,
permissions and the [complete endpoint catalog](../api/endpoints.md).

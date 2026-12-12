# HTTP API reference

Declarack's API lets you discover permitted management views, execute configured
operations, inspect tracked work, and automate configuration workflows. Call your
**running Declarack server**; the public documentation and browser demo are not a
hosted control-plane API.

- [Browse every endpoint](site/api/endpoints.md): generated paths, methods,
  access requirements, request fields and response descriptions.
- [Download OpenAPI 3.1 JSON](site/api/openapi.json): import into an API client or
  an OpenAPI viewer, then set the server to your installation's origin.
- [Make your first API call](site/tutorials/http-api.md): login, discover targets,
  run a read and sign out using only Python's standard library.

## Two different contracts

The **HTTP API** has fixed `/api/v1/...` routes. A **configured operation** is a
named read or write, with provider bindings and typed inputs supplied by adapter
YAML or system configuration. Adding `applications.list` does not add an HTTP
route. Call it through:

```http
POST /api/v1/targets/production/operations/applications.list/run
Content-Type: application/json
X-Declarack-Action: 1
X-Declarack-CSRF: <session csrf_token>
Cookie: declarack_session=<session cookie>

{}
```

Successful execution wraps the operation-defined JSON value in `result`:

```json
{"result": {"items": [{"id": "example", "name": "Example application"}]}}
```

This is an illustrative application contract, not a universal resource schema.
An operation might instead return an array, text, null, a preview, or a run handle.
Its optional JSONata `map` normalizes the executor response before it is returned.
Display mappings in a view or page do not change the API response.

## Authentication and headers

| Request | Required authentication and headers |
| --- | --- |
| `GET /api/v1/auth/session` | Public; returns `authenticated: false` when anonymous |
| `POST /api/v1/auth/login` | JSON `username` / `password`, `X-Declarack-Action: 1`; sets cookie and returns `csrf_token` |
| Other reads | Session cookie |
| Other writes, including read-only operation POSTs and logout | Session cookie, `X-Declarack-Action: 1`, `X-Declarack-CSRF: <csrf_token>` |

Send `Content-Type: application/json` for JSON bodies. Login has no existing-session
CSRF requirement. Session discovery can recover the current token for an existing
cookie. Cross-site writes are rejected; if supplied, `Origin` must match the
server origin. Scripts may omit `Origin`. Use HTTPS outside a trusted local setup.
The management REST API uses sessions, with no API-key or HTTP Basic login.
MCP has its own scoped bearer-token boundary at `/mcp`; those tokens do not
authenticate `/api/v1` management calls. Selected anonymous read routes are an
explicit exception to session authentication; see [public access](AUTHORIZATION.md). A credential
profile for an upstream system is **not** an API login credential.

A 401 requires signing in again. Account/role changes can revoke sessions; do not
assume a stored cookie remains valid indefinitely. See [users and TLS](USERS_AND_TLS.md)
for cookie attributes, expiration, bootstrap and recovery.

## Discovery and permissions

`GET /api/v1/targets` returns the caller-visible targets, enabled views, target-bound
pages, global pages, environments and batches. View/action metadata includes typed
input declarations for exposed calls. Standalone form metadata carries action
inputs as well. This is UI-oriented discovery, **not an exhaustive operation
registry**: explicitly enabled calls that have no visible view/form may require
consulting system configuration. No separate operation-catalog endpoint is provided.

An operation must be enabled for the selected target **and** permitted by the
caller's roles. Hiding a button or placing a page in an environment does not change
backend enforcement. Discovery is filtered; direct execution is checked again.

Current HTTP access boundaries:

| Surface | Access |
| --- | --- |
| Session/logout; targets and role discovery | Authenticated, except public session/login |
| Configured operation execution | Target/operation grants; some executors remain Administrator-only |
| Account listing/activity | `system.users.read` (or management grant) |
| Account changes | `system.users.manage`, plus delegation and protected-administrator rules |
| Configuration workflows, checks, run history, bulk and batch endpoints | Administrator |

[Authorization](AUTHORIZATION.md) describes role assignments and unsupported
permission scopes. When creating accounts, supply `roles` explicitly: omitting
them selects the Administrator role, subject to delegation rules. A target grant does not automatically grant the checks or run
history HTTP endpoints.

## Running operations

The JSON body contains operation arguments **directly**, not an `inputs` wrapper:

```http
POST /api/v1/targets/training/operations/tutorial.apps.inspect/run

{"id":"api"}
```

Use the binding's input declaration for required fields, types and allowed values.
Every operation uses POST, even reads. Writes may have operation-specific preview,
confirmation, digest or version inputs. Follow the configured workflow; a generic
HTTP confirmation flag does not replace an operation's reviewed-write contract.
Terminal open/read/write/resize/close and filesystem browsing are configured
operations too, not separate WebSocket or REST endpoints in this reference.

## Tracked runs and multi-target results

Some operations start durable work and return a handle:

```json
{"result":{"run_id":"example-run-id","status":"running"}}
```

Poll `GET /api/v1/runs/example-run-id`. The response is a run record directly,
without a `result` wrapper. Terminal statuses are `completed`, `failed`, and
`interrupted`; inspect step, recovery and error details. Run lists are bounded to
100 records. Do not retry a write merely because the initiating response was lost:
inspect existing runs and upstream state first. There is no generic cancel or
retry endpoint. See [operation plans](RESOURCE_CLONING_AND_PLANS.md).

Bulk preview/run endpoints return their own envelopes: preview produces a digest;
run requires the same selection, `confirmed: true`, and the reviewed digest, then
returns `run_id` / `status` directly. Batch calls return `results`, `passed` and
`failed`; HTTP 200 can include per-target failures. Check endpoints likewise return
observed check status, not an HTTP failure merely because a monitored service is down.

## Configuration automation

Prefer the reviewed editor workflow for new clients:

1. `GET /api/v1/settings` to obtain saved documents and their current `revision`.
2. `POST /api/v1/settings/review` with `revision`, `yaml`, and, for folder documents,
   `path` and `existing`. Inspect the returned diffs, warnings and digest.
3. `POST /api/v1/settings/changes/save` with the **same reviewed draft**, revision
   and returned `digest`.
4. For supported local file/folder workflows, `POST /api/v1/settings/reload` with
   the **new saved revision** to activate it. Resolve restart warnings first.

Save and activation are separate. A history restore creates a draft. Source import
uses `settings/import/review` then `settings/import/activate` with the reviewed
revision/digest; publication/export is a different workflow. Do not interchange
revision or digest tokens. Read again after a 409 rather than forcing a stale save.

Structured credentials, environments and role templates return `draft` and `review`
objects: post the draft fields plus `review.digest` to `settings/changes/save`.
Integration setup has its own preview/test/save actions. These request shapes are UI-oriented and
may evolve. Provider support differs: file management requires folder backing;
local history/reload and Git/Swarm publication have distinct capabilities. See
[configuration folders](CONFIG_FOLDERS.md) and [storage](STORAGE.md#active-system-configuration).
There is no blanket settings PATCH endpoint, credential-file upload endpoint, or
arbitrary database/file CRUD API.

## Errors and limits

Handled application API errors use JSON such as:

```json
{"error":"Operation permission denied."}
```

Additional detail fields may accompany `error`. Common statuses are 400 (invalid
body/inputs), 401 (session), 403 (permission/origin/headers), 404 (unknown or unavailable
resource), 409 (conflict or required review), 413 (body over 1 MiB), 429 (login
throttling), 502 (upstream failure), and 503 (storage/authentication unavailable or
stale active configuration). Not every endpoint emits every status.

Unknown framework URLs, a reverse proxy, or an unhandled server failure may return
non-JSON errors. Check status and content type before decoding a response. Successful
HTTP transport is separate from check health, run completion and per-target outcomes.

The API has no universal pagination, streaming or idempotency-key contract.
Individual operations and inventories impose their own bounds. Frontend table
pagination does not imply server-side API pagination.

## Coverage and stability

The catalog includes all registered `/api/v1` route/method pairs, excluding automatic
HEAD/OPTIONS entries. The OpenAPI document models fixed paths, authentication,
headers and top-level request fields; flexible response/configuration objects are
intentionally open schemas. It does not claim to specify every nested configuration
field or dynamically installed operation's result.

Versioned routes are the current implementation, **not a backwards-compatibility
promise**. Configuration/editor routes are marked `x-audience: ui-workflow` in the
specification. Old unversioned `/api/...` routes, frontend assets, and internal
adapter/Python interfaces are not supported automation contracts. The browser demo
simulates a subset and cannot validate real authentication or upstream execution.

The spec is published with the docs, not served by a new runtime `/openapi.json`
endpoint. No runtime dependency or image-size overhead is added. See
[maintaining the API reference](site/project/documentation.md#api-reference).

## MCP configuration server

`/mcp` is a separate, bearer-authenticated Streamable HTTP JSON-RPC endpoint for
configuration guidance/read/review/save/activation. Browser sessions and anonymous
grants cannot authenticate it; its tokens do not authenticate ordinary API routes.
Administrator browser sessions manage tokens with GET `/api/v1/settings/mcp`,
POST `/api/v1/settings/mcp/tokens` (`name`, `days`, `scopes`) and DELETE
`/api/v1/settings/mcp/tokens/{id}`, using normal action/CSRF headers for writes.
See [MCP setup](MCP.md) for client instructions, scopes and protocol limitations.

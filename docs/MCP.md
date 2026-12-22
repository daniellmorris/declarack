# Set up Declarack with an AI assistant

Declarack exposes an authenticated MCP server at `/mcp` on
its existing HTTP listener. It supplies configuration guidance, shared examples,
suggestions, configuration tools, workload inspection and reviewed deployments. No additional
server or AI API key is required. You supply the AI assistant.

## Start empty

An installation can use `targets: {}` while you configure its first connection.
When starting without an explicit configuration, Declarack detects a reachable
local Docker engine as before; if Docker cannot be reached, it starts with no
targets and displays **Set up with AI**. Administrator bootstrap and persistent
storage are still required; see [installation](../README.md) and
[users and TLS](USERS_AND_TLS.md). Removing every target from an existing
configuration is also supported, provided no remaining definition references it.

The empty home and Targets screens offer **Connect a server or API** and **Set up with AI**. The latter opens **Settings → AI assistant access** for setup. AI assistant access remains available after setup.

## Install the Codex or Claude Code plugin

For either client, use the [shared Declarack plugin](AI_PLUGINS.md). Settings → AI assistant access
shows client-specific installation commands. The package contains shared connection
and configuration skills plus a client-managed local connector. You enter your
installation URL and token in a private terminal prompt; neither is embedded in
the plugin. No extra hosted server or Python packages are needed.

The current package targets local Codex clients and Claude Code. It does not
register a public plugin directory listing or add OAuth. Other clients can connect
directly using the HTTP instructions below.

## Connect an assistant

1. Sign in as an administrator and open **Settings → AI assistant access**.
2. Create a named token with a lifetime of 1–30 days (7 by default). Copy it once;
   Declarack stores only its hash. Do not use your administrator password.
3. In an MCP client supporting remote Streamable HTTP and bearer headers, enter
   the URL shown in Settings and send `Authorization: Bearer <YOUR_MCP_TOKEN>`.
4. Paste the starter prompt from Settings, or choose the server's `setup` prompt.

Example for clients accepting `mcpServers`, `url` and `headers`:

```json
{
  "mcpServers": {
    "declarack": {
      "url": "https://declarack.example.com/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_MCP_TOKEN>"
      }
    }
  }
}
```

Client configuration formats differ. **This version uses manually provisioned
bearer tokens, not OAuth discovery or browser-based MCP sign-in.** OAuth-only
clients cannot connect. Store the token using your client's secret/environment
support when available; do not commit it to a repository or paste it into chat.

Use HTTPS with a certificate trusted by your client. A private address or
`localhost` works only when the client can reach that network. A cloud-hosted
assistant cannot normally reach a private LAN address. Proxy authentication such
as Cloudflare Access remains a separate requirement: the proxy must permit the
client's request in addition to Declarack's own token check. Forward the
Authorization header; do not remove either access boundary to troubleshoot.
Declarack does not add a second listener or publish a public tunnel for MCP.

## Access and revocation

MCP access is administrator-only in this version, including on installations with
anonymous dashboards. Each token belongs to its creating administrator; it does
not grant access through ordinary HTTP API routes or browser login cookies.
Cookies, Basic auth and query-string tokens cannot authenticate MCP.

| Token scope | Permitted tools |
| --- | --- |
| `read` | Guidance, resources, prompts and saved configuration |
| `configure` | Review and save configuration files |
| `activate` | Activate a saved revision |

Configuration tokens require `read`. Read access includes raw saved YAML, which
may contain inline secrets. Use a trusted assistant and prefer mounted credential
references. Documentation resources never read credential files. Configuration
changes can enable new operations and schedules when activated.

Select one or more targets when creating a workload token in **Settings → AI assistant access**.
Choose **Add full configuration access** to use the same credential for both.
Configuration access is installation-wide. Workload grants still apply only
to the selected targets and operations.

| Workload scope | Permitted tools |
| --- | --- |
| `workload_read` | List granted targets, list workload resources and inspect details |
| `workload_deploy` | Preview and apply saved Swarm stacks or Compose projects on the granted targets and check deployment runs |
| `service_scale`, `service_restart`, `service_rollback` | Independently grant the corresponding reviewed service action on selected Swarm targets |
| `operation:<name>` | Review and run that named operation where enabled on the selected targets |

Each call checks the token and its target grant. If the target definition changes,
issue a new token for it. Deployment access includes inspection. Token permissions
apply even to tools omitted from the caller’s tool list.

Revoke a token in **Settings → AI assistant access**. Revocation prevents subsequent calls
immediately; an already running request is not cancelled. Password resets,
disabling an account, changing its roles, **Revoke sessions**, and host account
recovery revoke all its MCP tokens too. Browser logout alone does not revoke
independent MCP tokens. Each administrator can retain at most 20 tokens; expired
records are discarded when creating a new token. Token creation/revocation records
secret-free account activity. Raw tokens are never saved in YAML or exports.

Tokens use the shared database (`framework.auth.mcp`, scoped by account), so they
survive controller restarts and are included in database backups/transfers. Protect
backups as credentials and revoke tokens after restoring an untrusted copy. There
is no extra database migration or worker process.

## Configuration conversation

Try “connect my Docker server”, “add a health check”, “notify me when it fails”, or
“build a dashboard across my targets”. Guidance suggests next steps based on the
active installation and links to maintained references and the same example
snippets used by the UI/docs.

The assistant should:

1. Call `configuration_guidance` and `configuration_read`.
2. Read relevant `declarack://guides/...` and `declarack://examples/...` resources.
3. Ask for server details, desired pages, and mounted credential paths. It cannot
   mount files, install software, or discover arbitrary server contents itself.
4. Draft a file and call `configuration_review` with `revision`, `yaml`, `path`,
   and `existing` (for a folder document).
5. Show the source/effective diff and warnings. Ask for approval unless the user
   explicitly opted out of save confirmation for the requested change. Call
   `configuration_save` with that exact draft, revision and returned `digest`.
6. Activate only when requested and the token grants it. Ask for confirmation
   unless the user opted out for activation too. Call `configuration_activate`
   with the latest saved `revision`. If a different revision was saved in the
   meantime, read it and verify exactly what would go live before continuing.
   For manual activation, use **Settings → Configuration → Activate saved changes**.
   If another client saves after your review, read the current revision and
   review your changes again before retrying the save.

Validation uses the implemented complete-merge schema. It does not prove network
reachability, secret mount availability at execution time or live upstream
responses. Review/save enforce the same digest, revision, history, provider and
write-back constraints as the configuration editor. Activation uses the existing
reload/restart rules. Authentication-provider changes may require a restart.
Single-document stores edit their existing document; folder stores can add files.
Saved files live in Declarack's configuration database; optional publication uses
the existing [storage workflow](STORAGE.md#active-system-configuration).

Chat confirmation is an assistant preference. The MCP client can still prompt
for permission to run a write tool, and Declarack enforces token scopes. Withhold
`activate` to keep final activation in the UI.

## Inspect and deploy workloads

1. Call `workload_targets` to discover granted targets. Use
   `workload_inventory` and `workload_inspect` to choose a workload. For a
   worker container or network, pass the owning node ID separately from the
   resource ID. Inspection returns selected fields and omits raw Docker
   inspect data. Inventory returns at most 100 items.
2. Call `deployment_preview` for a saved source. Choose `stack` on a Swarm
   target or `compose` on a standalone Docker target. The preview includes
   the source, digest and Git commit when applicable. Preview source can
   contain inline secrets or resolved Compose environment values.
3. Confirm in chat if you want the assistant to ask before deploying. You can
   also instruct it to proceed without asking. The token grants server-side
   permission. Declarack checks the token, target, current configuration,
   expiry and the exact reviewed source. Reviews expire after 15 minutes,
   are usable once and belong to the issuing token.
4. Call `deployment_apply` with the review ID and poll `deployment_status`
   with that same ID. Stack deploy uses update mode and verifies convergence.
   Compose runs detached and reports whether Compose accepted the update.
   Use workload inspection or the GUI to check application readiness.

MCP deploys sources saved through Declarack. Existing source types, credential
handling, digest checks and registry access follow the same adapter workflows
as the GUI. The dedicated deployment tools use Swarm update and Compose up
with volumes retained. Reviews and their status lookups are
controller-local and are discarded on restart. Accepted runs remain in the
GUI’s operation history.

## Service actions and configured operations

Select **Scale services**, **Restart services**, or **Roll back services** to
grant each action independently. Use `service_preview` with the target and
service ID. Scaling needs a replica count from 0 through 1000. Rollback
reviews the previous Docker service specification, including which top-level
fields changed. Use `operation_apply` with the review ID. Declarack rejects a
stale service version, and Docker checks the version again when applying.
Chat confirmation is optional. An accepted service action may still be rolling
out. Check service and task inventory for convergence.

For any other enabled named operation, select it under **Additional configured
operations**. The assistant uses `workload_targets` to discover what this token
can run, `operation_schema` to fetch the current typed inputs, and
`operation_preview` to validate an exact request before using
`operation_apply`. Grants follow the active configuration for that operation
name. These reviews validate inputs and pin the request. Live state and side
effects follow the adapter’s execution contract. Deployment and service
actions with dedicated tools use their dedicated grants and reviews.
Only grant operations whose side effects and output you trust.

## Transport and limitations

The endpoint implements stateless JSON responses over Streamable HTTP with
protocol versions `2025-11-25`, `2025-06-18` and `2025-03-26`. It supports initialize,
ping, tools, resources and the setup prompt. Clients send `Accept:
application/json, text/event-stream`, a JSON-RPC 2.0 request, and the negotiated
`MCP-Protocol-Version` on subsequent requests. Notifications receive HTTP 202.
There is no SSE subscription, session identifier, legacy SSE transport or stdio
server. Authenticated GET/DELETE return 405; invalid Origin headers are rejected.

The browser demo shows connection instructions but cannot accept MCP clients or
issue real tokens. The MCP server accepts only enabled named operations explicitly granted to
the token. The installation configuration defines their capabilities. Browser-based OAuth
and non-administrator setup roles are future extensions.

# Declarack plugins for Codex and Claude Code

The repository packages the same Declarack connection and configuration skills
for both clients. The plugin connects to your existing Declarack `/mcp` endpoint;
it does not install Declarack or add another hosted server.

## Requirements

- A Declarack installation with **Settings → MCP** available and an administrator
  account able to create an MCP token.
- A local Codex client with plugin/marketplace support, or Claude Code with plugin
  support. These packages are not Claude web/Desktop connectors or a public
  directory listing. Cloud-hosted clients do not automatically gain LAN access.
- Python 3.10+ available to the client as `python3`, and Git to obtain the package.
  No Python packages or AI API key are required by the connector.
- Network access from the client to your server, using a trusted HTTPS
  certificate. Plain HTTP is accepted only on loopback for local testing.

## Get the shared package and connect

Sign in to Declarack, open **Settings → MCP**, create a named token, and copy its
server URL and token. Read/configure access is sufficient for drafting and saving;
activation is a separate permission.

In your own terminal:

```sh
git clone https://github.com/daniellmorris/declarack.git
cd declarack
python3 plugins/declarack/scripts/mcp.py configure
```

If you already have a checkout containing the plugin, open it instead of cloning
again. Enter the MCP URL and token when prompted. Token entry is hidden. Do not
paste the token into chat, a command argument, a plugin manifest or a repository.
The helper requires an interactive terminal so credentials cannot fall back to
visible stdin entry.

The connection is saved outside the checkout/plugin at
`~/.config/declarack/mcp.json` (or `$XDG_CONFIG_HOME/declarack/mcp.json`). The helper
creates an owner-only file and replaces it atomically; POSIX permissions are
`0600`. Both clients share this connection. Windows uses the current user's
profile; restrict access to that account using Windows file permissions.

For a private CA or a trusted Declarack self-signed certificate:

```sh
python3 plugins/declarack/scripts/mcp.py configure --ca-file /path/to/trusted-ca.pem
```

This adds certificate trust; it never disables verification. Cloudflare Access or
another authentication proxy remains a separate requirement. The connector rejects
redirects rather than forwarding your credential to a different destination.

## Install in Codex

From the checkout root:

```sh
codex plugin marketplace add ./
codex plugin add declarack@declarack-plugins
```

Restart Codex/start a new session. In Codex desktop you can also install Declarack
from the added **Declarack** marketplace in Plugins. Use a current client with
plugin support; if `codex plugin add` is unavailable, use its plugin browser after
adding the marketplace.

The package supplies portable Agent Plugins `plugin.json` and `mcp.json`, plus a
Codex compatibility manifest. It includes an onboarding skill for connecting to
your installation. Public remote-plugin submission and per-customer hosted URL
templates are separate distribution features; installing this local stdio package
does not require either.

## Install in Claude Code

From the same checkout root:

```sh
claude plugin marketplace add ./
claude plugin install declarack@declarack-plugins
```

Use `./`, not a bare `.`, for the local marketplace source. Restart Claude Code.
The package supplies Claude's native `.claude-plugin/plugin.json` and `.mcp.json`.
It loads the same `skills/` directory and Python connector as Codex; no symlinks or
separate generated copies of the skills are needed.

## Try it

Ask either client:

> Use Declarack to help configure my first server. Suggest useful next steps and
> show the reviewed configuration changes before saving. Ask separately before
> activation.

The plugin has two shared skills:

- **declarack-connect:** establish or troubleshoot the connection, token and TLS.
- **declarack-configure:** read guidance/examples, draft files, review the full
  merge, save approved changes and activate separately when authorized.

The connector starts as a short-lived client-managed stdio process. It forwards
JSON-RPC to your configured `/mcp` endpoint with the bearer token. It has no
listener, background daemon, telemetry or extra server deployment. Installing or
connecting does not save or activate server configuration.

**Container lifecycle management and workload deployment are not exposed by this
version of Declarack's MCP server.** Plugin instructions cannot grant capabilities
that the server/token does not expose. See [MCP permissions and limitations](MCP.md).

## Verify, rotate and update

Check the connection without changing server configuration:

```sh
python3 plugins/declarack/scripts/mcp.py check
```

A successful check validates an authenticated MCP handshake, not every target's
network connection. For invalid/expired/revoked tokens, create a new one in Settings
and rerun `configure`. The connector reads the file for each request; reconnect
or restart the client if it previously marked the MCP server as failed. Never
print the connection file in chat. POSIX users should retain its `0600` mode.

For another connection file, set `DECLARACK_MCP_CONFIG` in the connector's process
environment using your client's MCP environment configuration. The package never
embeds an installation address or token. The shared default file is intended for
one selected installation per local account.

To update the plugin, update the checkout and refresh the native marketplace:

```sh
git pull
codex plugin marketplace upgrade declarack-plugins
claude plugin marketplace update declarack-plugins
claude plugin update declarack@declarack-plugins
```

Run only the commands for the clients you use. Then reinstall/refresh the plugin
through that client's plugin browser if necessary and restart the client. Keep the
checkout while it is registered as a local marketplace. Credential rotation does
not require updating the plugin.

Uninstall through the client's native plugin interface. This does not delete the
shared private connection file or revoke its server token, since another client
may still use it. Revoke the token in Declarack and remove the private file when
neither client needs it.

## Package ownership and validation

`plugins/declarack/skills/` and `plugins/declarack/scripts/mcp.py` are shared source.
Only manifests and marketplace metadata differ between clients. Codex resolves a
plugin-relative working directory; Claude resolves its native plugin-root
placeholder. Both launch the same `scripts/mcp.py` file. License and
release version metadata travel with the package. Bump all three plugin manifests
and the Claude marketplace version together for a plugin release.

From a development checkout, validate the native Claude files and both skills:

```sh
claude plugin validate plugins/declarack --strict
claude plugin validate .claude-plugin/marketplace.json --strict
```

The repository's connector tests exercise authentication forwarding, notification
framing, private credential storage, failures without secret leakage and redirect
rejection. Test native installations in isolated Codex/Claude configuration roots;
do not overwrite your regular client settings during packaging tests.

Client references: [Codex plugin packaging](https://developers.openai.com/plugins/build/plugins),
[Agent Plugins MCP format](https://agent-plugins.org/plugin-authors/mcp-servers),
[Claude plugin reference](https://code.claude.com/docs/en/plugins/manifest-reference).

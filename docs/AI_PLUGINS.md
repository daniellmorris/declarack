# Declarack plugins for Codex and Claude Code

The repository packages the same Declarack connection and configuration skills
for both clients. The plugin connects to your existing Declarack `/mcp` endpoint;
it does not install Declarack or add another hosted server.

## Requirements

- A Declarack installation with **Settings → AI assistant access** available and an administrator
  account able to create an MCP token.
- A local Codex client with plugin/marketplace support, or Claude Code with plugin
  support. These packages are not Claude web/Desktop connectors or a public
  directory listing. Cloud-hosted clients do not automatically gain LAN access.
- Python 3.10+ available to the client as `python3`, and Git to obtain the package.
  No Python packages or AI API key are required by the connector.
- Network access from the client to your server, using a trusted HTTPS
  certificate. Plain HTTP is accepted only on loopback for local testing.

## Install directly in Codex

Run these commands in your own terminal, from any folder:

```sh
codex plugin marketplace add daniellmorris/declarack
codex plugin add declarack@declarack-plugins
```

Codex downloads the marketplace and installs the plugin into its managed cache.
You do not need to clone the repository or locate its source directory. Restart
Codex/start a new session. In Codex desktop you can also install Declarack from the
added **Declarack** marketplace in Plugins. Use a current client with plugin
support; if `codex plugin add` is unavailable, use its plugin browser after adding
the marketplace.

## Install directly in Claude Code

From any folder:

```sh
claude plugin marketplace add daniellmorris/declarack
claude plugin install declarack@declarack-plugins
```

Claude Code downloads and manages the package. Restart the client after installation.
There is no manual repository clone or source-folder setup step.

## Connect the installed plugin

Sign in to Declarack, open **Settings → AI assistant access**, create a named token, and copy its
server URL and token. Read/configure access is sufficient for drafting and saving;
activation is a separate permission.

Ask the client:

> Use the Declarack connection skill to help me connect to my installation.

The connection skill resolves the helper bundled with its installed copy and gives
you the exact command to run in your own terminal. You do not need to find a cache
folder yourself. The command has this shape (the skill supplies the actual path):

```sh
python3 "/absolute/path/to/installed/plugin/scripts/mcp.py" configure
```

Enter the MCP URL and token at the terminal prompts. Token entry is hidden. Do not
paste the token into chat, a command argument, a plugin manifest or a repository.
The helper requires an interactive terminal so credentials cannot fall back to
visible stdin entry. Until connected, the client's MCP status may show a setup
error; the bundled connection skill is still available.

The connection is saved outside the managed plugin at
`~/.config/declarack/mcp.json` (or `$XDG_CONFIG_HOME/declarack/mcp.json`). The helper
creates an owner-only file and replaces it atomically; POSIX permissions are
`0600`. Both clients share this connection. Windows uses the current user's
profile; restrict access to that account using Windows file permissions.

For a private CA or a trusted Declarack self-signed certificate, ask the skill to
include `--ca-file /path/to/trusted-ca.pem` in the setup command. This adds
certificate trust; it never disables verification. Cloudflare Access or another
authentication proxy remains a separate requirement. The connector rejects
redirects rather than forwarding your credential to a different destination.

The package uses portable Agent Plugins files plus native Codex and Claude
compatibility manifests. Both load the same `skills/` directory and Python
connector. Public plugin-directory submission and hosted URL templates are
separate distribution features; this repository marketplace does not require them.

## Try it

Ask either client:

> Use Declarack to help configure my first server. Suggest useful next steps and
> show the reviewed configuration changes before saving. Ask separately before
> activation.

The plugin includes shared skills for connection, configuration and workloads:

- **declarack-connect:** establish or troubleshoot the connection, token and TLS.
- **declarack-configure:** read guidance/examples, draft files, review the full
  merge, then save or activate when requested and permitted. You can opt out of
  the assistant's chat confirmation for each step. The client may still ask you
  to allow the MCP tool call.
- **declarack-workloads:** inspect granted Docker targets and preview, deploy
  and track saved Swarm stacks or Compose projects.

The connector starts as a short-lived client-managed stdio process. It forwards
JSON-RPC to your configured `/mcp` endpoint with the bearer token. It has no
listener, background daemon, telemetry or extra server deployment. Installing or
connecting does not save or activate server configuration.

Create a target-scoped workload token in **Settings → AI assistant access**.
Choose inspection or inspection and deployment. Ask the assistant to show the
review and confirm in chat if you want to approve each deploy. See [MCP
permissions and limitations](MCP.md).


## Verify, rotate and update

Check the connection without changing server configuration:

```sh
python3 "/absolute/path/to/installed/plugin/scripts/mcp.py" check
```

The check lists the configuration actions granted by the token and the workload
permissions for each available target. It reads permission information without
loading saved configuration or applying changes.

A successful check validates an authenticated MCP handshake, not every target's
network connection. For invalid/expired/revoked tokens, create a new one in Settings
and rerun `configure`. The connector reads the file for each request; reconnect
or restart the client if it previously marked the MCP server as failed. Never
print the connection file in chat. POSIX users should retain its `0600` mode.

For another connection file, set `DECLARACK_MCP_CONFIG` in the connector's process
environment using your client's MCP environment configuration. The package never
embeds an installation address or token. The shared default file is intended for
one selected installation per local account.

To update, refresh the marketplace through your client:

```sh
codex plugin marketplace upgrade declarack-plugins
claude plugin marketplace update declarack-plugins
claude plugin update declarack@declarack-plugins
```

Run only the commands for the clients you use. Then reinstall/refresh the plugin
through that client's plugin browser if necessary and restart the client. Clients
manage source downloads and updates; no `git pull` is needed. Credential rotation
does not require updating the plugin.

Uninstall through the client's native plugin interface. This does not delete the
shared private connection file or revoke its server token, since another client
may still use it. Revoke the token in Declarack and remove the private file when
neither client needs it.

## Developer checkout and validation

`plugins/declarack/skills/` and `plugins/declarack/scripts/mcp.py` are shared source.
Only manifests and marketplace metadata differ between clients. Codex resolves a
plugin-relative working directory; Claude resolves its native plugin-root
placeholder. Both launch the same `scripts/mcp.py` file. License and
release version metadata travel with the package. Bump all three plugin manifests
and the Claude marketplace version together for a plugin release.

A manual checkout is only needed for contributing or testing unpublished changes.
Developers can register a checkout as a local marketplace with
`codex plugin marketplace add ./` or `claude plugin marketplace add ./`.
Normal users should use the direct repository installation above.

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

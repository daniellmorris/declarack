---
name: declarack-connect
description: Connect or troubleshoot this client's authenticated Declarack MCP connection, including a first installation, server URL, expired token or private certificate.
---

# Connect to Declarack

This plugin supplies a local stdio connector to the user's existing Declarack
installation. It does not install Declarack or run another hosted service.
Python 3.10+ must be available as `python3` to the client process.

If Declarack MCP tools are already available, call `configuration_guidance` for
a configuration token or `workload_targets` for a workload token. Match tools by their
logical names; clients add different plugin/server prefixes.

Otherwise:

1. Ask which Declarack installation the user wants if it is not already clear.
   Direct them to sign in and open **Settings → AI assistant access**, create a named token and
   copy its URL and token. Use `read` for guidance; `configure` adds reviewed
   saving, and `activate` separately permits activation. For workloads, select
   the targets and grant the required inspection, deployment, service actions,
   or named operations. Use **Add full configuration access** if the same
   connection should also manage configuration.
2. Resolve the bundled [connection helper](../../scripts/mcp.py) relative to this
   installed skill. Give the user its actual command:
   `python3 "/absolute/path/to/scripts/mcp.py" configure`.
   Use the installed copy, including when the client downloaded it from a GitHub
   marketplace. Do not ask the user to clone the repository or locate cache folders.
   They enter the URL and token in their own terminal; token entry is hidden.
   Do not ask them to paste a token/password into chat or put it in a command,
   plugin manifest, repository or Declarack YAML.
3. The helper saves a private connection file at
   `~/.config/declarack/mcp.json`, or beneath `XDG_CONFIG_HOME` when set.
   `DECLARACK_MCP_CONFIG` selects another connection file for clients that need it.
   After setup, ask the user to restart their client or reconnect the MCP server.
4. Verify configuration access with `configuration_guidance` and workload
   access with `workload_targets`, as applicable. The helper's `check` command
   lists configuration actions and workload permissions by target. Report which
   permissions were verified.

Use the user's existing connection rather than replacing it unnecessarily.
A 401 means the token is invalid, expired or revoked; create a replacement in
Settings and rerun `configure`. For TLS trust, use a certificate trusted by the
client or `configure --ca-file /path/to/trusted-ca.pem`. Do not disable TLS
verification. LAN/localhost endpoints require a client on that network.
Cloudflare Access and other proxy authentication are separate prerequisites.
The connector rejects redirects and non-loopback plain HTTP endpoints.

Both Codex and Claude use the same private connection file. Account password or
role changes and session revocation revoke MCP tokens; normal browser logout does
not. The tools available over the connection depend on the token's grants.
For deployments and other workload actions, follow the packaged workload skill.

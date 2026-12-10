import React, { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Input,
  Select,
  Textarea,
} from "../../components/ui/primitives";
import ConfirmationDialog from "../../components/ui/confirmation-dialog";

export function AISetupGuide() {
  return (
    <Card className="mb-5 space-y-3 p-5">
      <h2 className="text-lg font-semibold">Set up with AI</h2>
      <p>
        Connect your AI assistant to Declarack using MCP. It can ask about your
        servers, suggest useful dashboards and checks, and draft configuration
        files for you to review.
      </p>
      <ol className="list-decimal space-y-1 pl-5 text-sm">
        <li>Open Settings → MCP and create an access token.</li>
        <li>
          Install the Declarack plugin for Codex or Claude, then connect it
          using your server URL and token.
        </li>
        <li>
          Ask it to help configure Declarack. Review the changes before saving,
          then activate separately.
        </li>
      </ol>
      <div className="flex flex-wrap gap-2">
        <Button asChild>
          <a href="#/settings/~mcp">Connect an AI assistant</a>
        </Button>
        <Button asChild variant="outline">
          <a href="#/~integrations">Set up manually</a>
        </Button>
      </div>
    </Card>
  );
}

export default function MCPPage({ api }) {
  const [info, setInfo] = useState(null);
  const [name, setName] = useState("");
  const [client, setClient] = useState("codex");
  const [days, setDays] = useState("7");
  const [access, setAccess] = useState("configure");
  const [activate, setActivate] = useState(false);
  const [created, setCreated] = useState(null);
  const [revoking, setRevoking] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const endpoint = new URL(
    info?.endpoint || "/mcp",
    typeof window === "undefined"
      ? "https://declarack.example.com"
      : window.location.origin,
  ).href;
  const config = JSON.stringify(
    {
      mcpServers: {
        declarack: {
          url: endpoint,
          headers: { Authorization: "Bearer <YOUR_MCP_TOKEN>" },
        },
      },
    },
    null,
    2,
  );
  const prompt =
    "Help me configure Declarack. Read configuration_guidance and configuration_read, suggest useful next steps, and ask for the server details you need. Draft configuration files and show me the reviewed changes before saving. Ask separately before activation.";
  async function read() {
    setInfo(await api("v1/settings/mcp"));
  }
  useEffect(() => {
    read().catch((reason) => setError(reason.message));
  }, []);
  async function create(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setCreated(null);
    try {
      const scopes = [
        "read",
        ...(access === "configure" ? ["configure"] : []),
        ...(activate ? ["activate"] : []),
      ];
      setCreated(
        await api("v1/settings/mcp/tokens", "POST", {
          name,
          days: Number(days),
          scopes,
        }),
      );
      setName("");
      await read();
    } catch (reason) {
      setError(reason.message);
    } finally {
      setBusy(false);
    }
  }
  async function copyToken() {
    try {
      await navigator.clipboard.writeText(created.token);
    } catch {
      setError("Copy failed. Select and copy the token field.");
    }
  }
  async function revoke() {
    setBusy(true);
    setError("");
    try {
      await api("v1/settings/mcp/tokens/" + revoking.id, "DELETE");
      if (created?.id === revoking.id) setCreated(null);
      setRevoking(null);
      await read();
    } catch (reason) {
      setError(reason.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-semibold">MCP · Set up with AI</h1>
        <p className="mt-2 text-muted-foreground">
          Let a trusted AI assistant help you write and maintain Declarack’s
          configuration files.
        </p>
      </div>
      {error && (
        <Alert variant="destructive" role="alert">
          {error}
        </Alert>
      )}
      {info?.available === false && <Alert>{info.message}</Alert>}
      <Card className="space-y-4 p-5">
        <h2 className="text-lg font-semibold">1. Create an access token</h2>
        <p className="text-sm text-muted-foreground">
          Administrator accounts only. Tokens grant access to saved
          configuration, which may include inline secrets. MCP provides
          configuration tools without direct workload or account actions.
          Password resets, role changes and session revocation also revoke MCP
          tokens.
        </p>
        <form onSubmit={create} className="grid gap-4">
          <label className="grid gap-1">
            Token name
            <Input
              required
              maxLength={80}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="My AI assistant"
            />
          </label>
          <label className="grid gap-1">
            Expires after
            <Select value={days} onChange={(e) => setDays(e.target.value)}>
              <option value="1">1 day</option>
              <option value="7">7 days</option>
              <option value="30">30 days</option>
            </Select>
          </label>
          <label className="grid gap-1">
            Access
            <Select value={access} onChange={(e) => setAccess(e.target.value)}>
              <option value="read">Read guidance and configuration</option>
              <option value="configure">
                Read, review and save configuration
              </option>
            </Select>
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={activate}
              onChange={(e) => setActivate(e.target.checked)}
            />
            Also allow activation of saved configuration
          </label>
          <div>
            <Button disabled={busy || !info?.available || !name.trim()}>
              Create token
            </Button>
          </div>
        </form>
        {created && (
          <Alert>
            <p className="mb-2 font-medium">
              Copy this token now. It is shown only once.
            </p>
            <Input
              aria-label="New MCP access token"
              readOnly
              type="password"
              value={created.token}
            />
            <Button className="mt-2" variant="outline" onClick={copyToken}>
              Copy token
            </Button>
            <Button
              className="ml-2"
              variant="outline"
              onClick={() => setCreated(null)}
            >
              Dismiss token
            </Button>
          </Alert>
        )}
      </Card>
      <Card className="space-y-4 p-5">
        <h2 className="text-lg font-semibold">2. Connect your assistant</h2>
        <label className="grid gap-1">
          MCP server URL
          <Input readOnly value={endpoint} />
        </label>
        <label className="grid gap-1">
          AI client
          <Select
            value={client}
            onChange={(event) => setClient(event.target.value)}
          >
            <option value="codex">Codex</option>
            <option value="claude">Claude Code</option>
            <option value="other">Other MCP client</option>
          </Select>
        </label>
        {client === "other" ? (
          <>
            <p>
              Use Streamable HTTP with an{" "}
              <code>Authorization: Bearer &lt;YOUR_MCP_TOKEN&gt;</code> header.
              Use your MCP token, not your administrator password.
            </p>
            <label className="grid gap-1">
              Example client configuration
              <Textarea readOnly rows={11} value={config} />
            </label>
            <p className="text-sm text-muted-foreground">
              Client formats vary. OAuth-only clients are not supported yet.
            </p>
          </>
        ) : (
          <>
            <p>
              The Declarack plugin includes shared connection and configuration
              skills. It requires Python 3.10+ available as <code>python3</code>{" "}
              on your computer.
            </p>
            <label className="grid gap-1">
              Get the plugin source
              <Textarea
                readOnly
                rows={3}
                value={
                  "git clone https://github.com/daniellmorris/declarack.git\ncd declarack"
                }
              />
            </label>
            <p className="text-sm text-muted-foreground">
              If you already have a checkout, open its folder instead. These
              commands use your own terminal, not the Declarack server.
            </p>
            <label className="grid gap-1">
              Connect and install in{" "}
              {client === "codex" ? "Codex" : "Claude Code"}
              <Textarea
                readOnly
                rows={4}
                value={
                  "python3 plugins/declarack/scripts/mcp.py configure\n" +
                  (client === "codex"
                    ? "codex plugin marketplace add ./\ncodex plugin add declarack@declarack-plugins"
                    : "claude plugin marketplace add ./\nclaude plugin install declarack@declarack-plugins")
                }
              />
            </label>
            <p>
              When prompted, enter the MCP server URL above and your token from
              step 1. Token entry is hidden. The helper saves it privately
              outside the plugin and repository. Never paste the token into
              chat.
            </p>
            <p className="text-sm text-muted-foreground">
              Restart the client after installation. For Codex desktop, you can
              also install Declarack from the added Declarack marketplace in
              Plugins. Both clients use the same saved connection. The connector
              starts automatically with the plugin; no extra hosted server is
              needed.
            </p>
          </>
        )}
        <p className="text-sm text-muted-foreground">
          Use HTTPS with a trusted certificate. Your assistant must be able to
          reach this address; private addresses require a locally connected
          client. Reverse-proxy sign-in such as Cloudflare Access is a separate
          access requirement. These packages target local Codex clients and
          Claude Code, not Claude web/Desktop connectors or a public plugin
          directory listing.
        </p>
        <h2 className="text-lg font-semibold">3. Try a setup conversation</h2>
        <Textarea
          aria-label="Starter prompt"
          readOnly
          rows={4}
          value={prompt}
        />
        <p className="text-sm text-muted-foreground">
          Try “connect my Docker server”, “add a health check”, or “create a
          dashboard”. Changes use the same validation and review checks as
          Settings. Saving and activation are separate. User approval is
          requested by the assistant; token permissions determine what it can
          execute.
        </p>
      </Card>
      <Card className="space-y-3 p-5">
        <h2 className="text-lg font-semibold">Your access tokens</h2>
        {info?.tokens.length === 0 && <p>No MCP access tokens.</p>}
        {info?.tokens.map((token) => (
          <div
            key={token.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border p-3"
          >
            <div>
              <strong>{token.name}</strong>
              <p className="text-sm text-muted-foreground">
                {token.scopes.join(", ")} ·{" "}
                {token.expires * 1000 <= Date.now() ? "Expired" : "Expires"}{" "}
                {new Date(token.expires * 1000).toLocaleString()}
              </p>
            </div>
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => setRevoking(token)}
            >
              Revoke
            </Button>
          </div>
        ))}
      </Card>
      {revoking && (
        <ConfirmationDialog
          title="Revoke MCP access?"
          busy={busy}
          onCancel={() => setRevoking(null)}
        >
          <p>
            Revoke “{revoking.name}”? The connected assistant will lose access
            immediately.
          </p>
          <div className="mt-4 flex gap-2">
            <Button disabled={busy} onClick={revoke}>
              Revoke access
            </Button>
            <Button
              variant="outline"
              data-dialog-cancel
              disabled={busy}
              onClick={() => setRevoking(null)}
            >
              Cancel
            </Button>
          </div>
        </ConfirmationDialog>
      )}
    </div>
  );
}

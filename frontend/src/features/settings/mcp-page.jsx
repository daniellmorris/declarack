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
      <h1 className="text-2xl font-semibold">Connect your first target</h1>
      <p>
        Connect Docker, an SSH host, or an HTTP API to see its resources in
        Declarack. You can also use an AI assistant to help configure the
        connection.
      </p>
      <div className="flex flex-wrap gap-2">
        <Button asChild>
          <a href="#/~integrations">Connect a server or API</a>
        </Button>
        <Button asChild variant="outline">
          <a href="#/settings/~mcp">Set up with AI</a>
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
  const [access, setAccess] = useState("read");
  const [activate, setActivate] = useState(false);
  const [combineConfiguration, setCombineConfiguration] = useState(false);
  const [targets, setTargets] = useState([]);
  const [serviceActions, setServiceActions] = useState([]);
  const [operations, setOperations] = useState([]);
  const selectedTargets = (info?.targets || []).filter((target) =>
    targets.includes(target.id),
  );
  const hasSwarm = selectedTargets.some(
    (target) => target.provider === "docker_swarm",
  );
  const availableOperations = [
    ...new Set(selectedTargets.flatMap((target) => target.operations || [])),
  ].sort();
  const workload = access === "workload_read" || access === "workload_deploy";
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
  const prompt = workload
    ? "Use Declarack to list the targets this token can access and inspect the workloads. If I request a write action, show me the review and ask before applying unless I say to proceed without confirmation."
    : "Help me configure Declarack. Read configuration_guidance and configuration_read, suggest useful next steps, and ask for the server details you need. Draft configuration files and show me the reviewed changes before saving. Ask separately before activation.";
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
      const scopes = workload
        ? [
            "workload_read",
            ...(combineConfiguration ? ["read", "configure", "activate"] : []),
            ...(access === "workload_deploy" ? ["workload_deploy"] : []),
            ...(hasSwarm ? serviceActions : []),
            ...operations
              .filter((operation) => availableOperations.includes(operation))
              .map((operation) => "operation:" + operation),
          ]
        : [
            "read",
            ...(access === "configure" ? ["configure"] : []),
            ...(activate ? ["activate"] : []),
          ];
      setCreated(
        await api("v1/settings/mcp/tokens", "POST", {
          name,
          days: Number(days),
          scopes,
          ...(workload ? { targets } : {}),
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
          Let a trusted AI assistant help configure Declarack or work with
          selected targets.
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
          Administrator accounts only. Configuration tokens can read saved
          configuration, which may include inline secrets. Workload tokens grant
          access to the selected targets. Password resets, role changes and
          session revocation revoke these tokens.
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
              <option value="workload_read">
                Inspect workloads on selected targets
              </option>
              <option value="workload_deploy">
                Inspect and deploy on selected targets
              </option>
            </Select>
          </label>
          {workload ? (
            <fieldset className="grid gap-2">
              <legend className="mb-1 font-medium">Targets</legend>
              {(info?.targets || []).map((target) => (
                <label className="flex items-center gap-2" key={target.id}>
                  <input
                    type="checkbox"
                    checked={targets.includes(target.id)}
                    onChange={(event) =>
                      setTargets(
                        event.target.checked
                          ? [...targets, target.id]
                          : targets.filter((id) => id !== target.id),
                      )
                    }
                  />
                  {target.label} ({target.id})
                </label>
              ))}
              {!info?.targets?.length && (
                <p>Add a target to create a workload token.</p>
              )}
              {access === "workload_deploy" && (
                <p className="text-sm text-muted-foreground">
                  This token can apply reviewed sources to these targets. Ask
                  your assistant to confirm in chat if you want to approve each
                  deployment. Previews may include inline secrets.
                </p>
              )}
            </fieldset>
          ) : (
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={activate}
                onChange={(e) => setActivate(e.target.checked)}
              />
              Allow this token to activate saved changes
            </label>
          )}
          {workload && (
            <label className="grid gap-1">
              <span className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={combineConfiguration}
                  onChange={(event) =>
                    setCombineConfiguration(event.target.checked)
                  }
                />
                Add full configuration access
              </span>
              <span className="text-sm text-muted-foreground">
                This grants installation-wide configuration read, save and
                activation. Saved configuration can include secrets.
              </span>
            </label>
          )}
          {workload && hasSwarm && (
            <fieldset className="grid gap-2">
              <legend className="mb-1 font-medium">
                Swarm service actions
              </legend>
              {Object.entries({
                service_scale: "Scale services",
                service_restart: "Restart services",
                service_rollback: "Roll back services",
              }).map(([scope, label]) => (
                <label className="flex items-center gap-2" key={scope}>
                  <input
                    type="checkbox"
                    checked={serviceActions.includes(scope)}
                    onChange={(event) =>
                      setServiceActions(
                        event.target.checked
                          ? [...serviceActions, scope]
                          : serviceActions.filter((item) => item !== scope),
                      )
                    }
                  />
                  {label}
                </label>
              ))}
            </fieldset>
          )}
          {workload && availableOperations.length > 0 && (
            <details className="space-y-2">
              <summary className="cursor-pointer font-medium">
                Additional configured operations
              </summary>
              <p className="text-sm text-muted-foreground">
                Grant individual operations on the selected targets. These
                permissions can include writes or access to sensitive results.
              </p>
              <div className="grid max-h-72 gap-2 overflow-y-auto">
                {availableOperations.map((operation) => (
                  <label className="flex items-center gap-2" key={operation}>
                    <input
                      type="checkbox"
                      checked={operations.includes(operation)}
                      onChange={(event) =>
                        setOperations(
                          event.target.checked
                            ? [...operations, operation]
                            : operations.filter((item) => item !== operation),
                        )
                      }
                    />
                    {operation}
                  </label>
                ))}
              </div>
            </details>
          )}
          <div>
            <Button
              disabled={
                busy ||
                !info?.available ||
                !name.trim() ||
                (workload && !targets.length)
              }
            >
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
              The Declarack plugin includes connection, configuration, and
              workload skills. It requires Python 3.10+ available as{" "}
              <code>python3</code> on your computer.
            </p>
            <label className="grid gap-1">
              Install in {client === "codex" ? "Codex" : "Claude Code"}
              <Textarea
                readOnly
                rows={3}
                value={
                  client === "codex"
                    ? "codex plugin marketplace add daniellmorris/declarack\ncodex plugin add declarack@declarack-plugins"
                    : "claude plugin marketplace add daniellmorris/declarack\nclaude plugin install declarack@declarack-plugins"
                }
              />
            </label>
            <p>
              The client downloads and manages the plugin. You do not need to
              clone the repository or find its source folder.
            </p>
            <p>
              Restart the client and ask: “Use the Declarack connection skill to
              help me connect.” It will give you the setup command for its
              installed copy. Enter the MCP server URL above and your token in
              your own terminal; token entry is hidden. Never paste the token
              into chat.
            </p>
            <p className="text-sm text-muted-foreground">
              For Codex desktop, you can also install Declarack from the added
              Declarack marketplace in Plugins. Both clients use the same
              private connection file outside the plugin. The connector starts
              automatically; no extra hosted server is needed.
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
          Settings. You can ask the assistant to skip chat confirmation for
          saving or activation. Your client may still prompt to allow a tool
          call, and the token only grants the permissions you selected.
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
              {token.targets?.length > 0 && (
                <p className="text-sm text-muted-foreground">
                  {token.targets.join(", ")}
                </p>
              )}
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

import React, { useEffect, useState } from "react";
import {
  Alert,
  Card,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/primitives";
import { useWorkspaceLink } from "../../app/workspace-navigation";
const when = (value) => (value ? new Date(value * 1000).toLocaleString() : "—");
export function RunSteps({ run }) {
  if (!run) return null;
  return (
    <section className="my-4 space-y-3" aria-label="Operation progress">
      <h2>Operation: {run.status}</h2>
      <a className="view-link" href={"#/~runs/" + run.id}>
        Run {run.id.slice(0, 12)}
      </a>
      {run.error && (
        <Alert variant="destructive" role="alert">
          {run.error}
        </Alert>
      )}
      {[
        ["Steps", run.steps],
        ["Declared recovery", run.recovery],
      ]
        .filter(([, steps]) => steps.length)
        .map(([title, steps]) => (
          <div key={title}>
            <h3>{title}</h3>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Step</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Result</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {steps.map((step) => (
                  <TableRow key={step.id}>
                    <TableCell>
                      {step.title}
                      <small className="block">
                        {step.retry_safe
                          ? "Declared retry-safe"
                          : "Do not retry automatically"}
                      </small>
                    </TableCell>
                    <TableCell>{step.status}</TableCell>
                    <TableCell>
                      <pre className="max-h-40 max-w-xl overflow-auto whitespace-pre-wrap">
                        {step.error ||
                          JSON.stringify(step.result ?? "", null, 2)}
                      </pre>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        ))}
    </section>
  );
}
export default function OperationRuns({ api, runId, revision }) {
  const workspaceLink = useWorkspaceLink();
  const [data, setData] = useState(null),
    [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    async function refresh() {
      try {
        const next = await api(
          "v1/runs" + (runId ? "/" + encodeURIComponent(runId) : ""),
        );
        if (active) {
          setData(next);
          setError("");
        }
      } catch (failure) {
        if (active) setError(failure.message);
      }
    }
    refresh();
    const timer = setInterval(refresh, 2000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [api, runId, revision]);
  const metadata = runId ? data?.metadata : undefined;
  const tracked = metadata?.operation === "git-deploy";
  return (
    <>
      <div className="page-head">
        <h1>{runId ? "Operation details" : "Operations"}</h1>
      </div>
      {!tracked && (
        <p className="mb-4 text-sm text-muted-foreground">
          Server-owned plans continue if the browser closes. Inspect resources
          after an interruption. An automated workflow may schedule a new run
          under its retry policy.
        </p>
      )}
      {error && <Alert variant="destructive">{error}</Alert>}
      {data &&
        (runId ? (
          <Card className="detail-body">
            {tracked ? (
              <>
                {metadata.source_view && (
                  <a
                    className="view-link"
                    href={workspaceLink(
                      data.target,
                      metadata.source_view,
                      metadata.source_name,
                    )}
                  >
                    Back to deployment
                  </a>
                )}
                <p>
                  {metadata.source_name} · {data.target} · {when(data.started)}
                </p>
                <p className="break-all">
                  Git commit <code>{metadata.commit}</code>
                </p>
              </>
            ) : (
              <p>
                {data.metadata.operation} · {data.target} · {when(data.started)}
              </p>
            )}
            <RunSteps run={data} />
            {tracked && ["failed", "interrupted"].includes(data.status) && (
              <p>
                Push a corrected commit to the tracked branch. Declarack checks
                for it on the next branch poll. Refresh the deployment status to
                confirm recovery.
              </p>
            )}
            <details>
              <summary>Recovery metadata and result</summary>
              <pre className="overflow-auto whitespace-pre-wrap">
                {JSON.stringify(
                  { metadata: data.metadata, result: data.result },
                  null,
                  2,
                )}
              </pre>
            </details>
          </Card>
        ) : (
          <Card>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Operation</TableHead>
                  <TableHead>Target</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Started</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.runs.map((run) => (
                  <TableRow key={run.id}>
                    <TableCell>
                      <a className="view-link" href={"#/~runs/" + run.id}>
                        {run.metadata.operation || run.id}
                      </a>
                      <div>{run.metadata.source_name}</div>
                    </TableCell>
                    <TableCell>{run.target}</TableCell>
                    <TableCell>{run.status}</TableCell>
                    <TableCell>{when(run.started)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            {!data.runs.length && (
              <p className="empty">No recorded operations yet.</p>
            )}
          </Card>
        ))}
    </>
  );
}

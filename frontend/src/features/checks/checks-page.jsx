import React, { useEffect, useState } from "react";
import {
  Alert,
  Badge,
  Button,
  Card,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/primitives";

const when = (value) =>
  value ? new Date(value * 1000).toLocaleString() : "Never";
export default function Checks({ api, revision, checkId, readOnly = false }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const endpoint =
    "v1/checks" + (checkId ? "/" + encodeURIComponent(checkId) : "");
  useEffect(() => {
    let cancelled = false;
    setData(null);
    setError("");
    async function refresh() {
      try {
        const next = await api(endpoint);
        if (!cancelled) {
          setData(next);
          setError("");
        }
      } catch (failure) {
        if (!cancelled) setError(failure.message);
      }
    }
    refresh();
    const timer = setInterval(refresh, 10000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [api, endpoint, revision]);
  async function action(id, name) {
    setBusy(true);
    setError("");
    try {
      await api("v1/checks/" + encodeURIComponent(id) + "/" + name, "POST", {});
      setData(await api(endpoint));
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }
  const checks = data ? (checkId ? [data.check] : data.checks) : [];
  return (
    <>
      <div className="page-head">
        <h1>{checkId ? data?.check?.title || "Check details" : "Checks"}</h1>
        {!readOnly && (
          <Button asChild>
            <a href="#/~checks/~new">Create check</a>
          </Button>
        )}
      </div>
      {!readOnly ? (
        <p className="mb-4 text-sm text-muted-foreground">
          Checks run against targets independently of environment membership.
          Definitions live in configuration; results and alarm transitions
          persist in the data volume. Configure failure and recovery alerts in{" "}
          <a className="view-link" href="#/settings/~notifications">
            Notifications
          </a>
          .
        </p>
      ) : (
        <p className="mb-4 text-sm text-muted-foreground">
          Public service status and recent results.
        </p>
      )}
      {error && <Alert variant="destructive">{error}</Alert>}
      {!data && !error && <p role="status">Loading checks…</p>}
      {data && !checks.length && (
        <Alert>
          {readOnly
            ? "No public checks available."
            : "No checks configured. Choose Create check to start monitoring."}
        </Alert>
      )}
      {checks.length > 0 && (
        <Card className="overflow-auto">
          <Table aria-label="Checks">
            <TableHeader>
              <TableRow>
                <TableHead>{readOnly ? "Check" : "Check / target"}</TableHead>
                <TableHead>State</TableHead>
                <TableHead>Last result</TableHead>
                <TableHead>Schedule</TableHead>
                {!readOnly && <TableHead>Actions</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {checks.map((check) => (
                <TableRow key={check.id}>
                  <TableCell>
                    <a
                      className="view-link"
                      href={"#/~checks/" + encodeURIComponent(check.id)}
                    >
                      {check.title}
                    </a>
                    {!readOnly && (
                      <div className="text-xs text-muted-foreground">
                        {check.target} · {check.operation || "Connection test"}
                      </div>
                    )}
                  </TableCell>
                  <TableCell>
                    <Badge
                      variant={
                        check.state === "failing"
                          ? "destructive"
                          : check.state === "healthy"
                            ? "active"
                            : "muted"
                      }
                    >
                      {check.state}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    {check.message}
                    <div className="text-xs text-muted-foreground">
                      Checked: {when(check.checked)}
                      <br />
                      Last success: {when(check.last_success)}
                    </div>
                  </TableCell>
                  <TableCell>
                    Every {check.every}s
                    <div className="text-xs text-muted-foreground">
                      {check.failures} consecutive failures · {check.successes}{" "}
                      successes
                    </div>
                  </TableCell>
                  {!readOnly && (
                    <TableCell>
                      <div className="row-actions">
                        <Button asChild variant="outline">
                          <a
                            href={
                              "#/~checks/" +
                              encodeURIComponent(check.id) +
                              "/~edit"
                            }
                          >
                            Edit check
                          </a>
                        </Button>
                        <Button
                          variant="outline"
                          disabled={busy || check.state === "paused"}
                          title="Run this check now and record its result"
                          onClick={() => action(check.id, "run")}
                        >
                          Run now
                        </Button>
                        <Button
                          variant="outline"
                          disabled={busy || !check.enabled}
                          title="Pause or resume scheduled collection"
                          onClick={() =>
                            action(check.id, check.paused ? "resume" : "pause")
                          }
                        >
                          {check.paused ? "Resume" : "Pause"}
                        </Button>
                      </div>
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      )}
      {data?.history && (
        <>
          <h2 className="my-4">Recent results</h2>
          <Card className="overflow-auto">
            <Table aria-label="Check history">
              <TableHeader>
                <TableRow>
                  <TableHead>Time</TableHead>
                  <TableHead>Result</TableHead>
                  <TableHead>Alarm state</TableHead>
                  <TableHead>Details</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.history.map((row) => (
                  <TableRow key={row.sequence}>
                    <TableCell>{when(row.checked)}</TableCell>
                    <TableCell>
                      {row.ok ? "Passed" : "Failed"} · {row.duration_ms}ms
                    </TableCell>
                    <TableCell>
                      {row.state}
                      {row.transition ? " · transition" : ""}
                    </TableCell>
                    <TableCell>{row.message}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            {!data.history.length && <p className="empty">No results yet.</p>}
          </Card>
        </>
      )}
    </>
  );
}

import React, { useEffect, useState } from "react";
import { Alert, Button, Card, Select } from "../../components/ui/primitives";
export default function ConfigurationHistory({
  api,
  path,
  disabled,
  onDraft,
  refresh,
}) {
  const [history, setHistory] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [selected, setSelected] = useState("");
  useEffect(() => {
    let active = true;
    api("v1/settings/history")
      .then((value) => {
        if (active) {
          setHistory(value);
          setError("");
        }
      })
      .catch((error) => {
        if (active) setError(error.message);
      });
    return () => {
      active = false;
    };
  }, [api, refresh]);
  async function restore() {
    setBusy(true);
    setError("");
    try {
      onDraft(
        await api(
          "v1/settings/history/" + encodeURIComponent(selected) + "/draft",
          "POST",
          { path },
        ),
      );
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }
  const revisions = (history?.revisions || []).filter((r) =>
    r.paths.includes(path),
  );
  return (
    <Card className="space-y-3 p-4">
      <h2>Revision history</h2>
      {error && <Alert variant="destructive">{error}</Alert>}
      {history?.supported === false ? (
        <p>
          Use your Git history or Swarm service rollback for this storage
          provider.
        </p>
      ) : (
        <>
          <p className="text-sm text-muted-foreground">
            Keeps up to {history?.limit || 20} local source snapshots in the
            data directory. Restore loads one file into a draft; review and save
            it before reloading.
          </p>
          {!path ? (
            <p>Select a source file to view its revisions.</p>
          ) : !revisions.length ? (
            <p>
              No saved revisions for this file yet. History starts with the
              first reviewed save.
            </p>
          ) : (
            <>
              <Select
                aria-label="Saved revision"
                value={selected}
                disabled={disabled || busy}
                onChange={(event) => setSelected(event.target.value)}
              >
                <option value="">Choose a revision…</option>
                {revisions.map((r) => (
                  <option key={r.id} value={r.id}>
                    {new Date(r.created * 1000).toLocaleString()} · {r.reason}
                  </option>
                ))}
              </Select>
              <Button
                variant="outline"
                disabled={
                  disabled ||
                  busy ||
                  !selected ||
                  !revisions.some((r) => r.id === selected)
                }
                onClick={restore}
              >
                Restore to draft
              </Button>
            </>
          )}
        </>
      )}
    </Card>
  );
}

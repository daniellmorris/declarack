import React, { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/primitives";

export default function FileBrowser({ action, scope, run, back, backLabel }) {
  const [path, setPath] = useState("");
  const [offset, setOffset] = useState(0);
  const [listing, setListing] = useState(null);
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let cancelled = false;
    setBusy(true);
    setError("");
    setPreview(null);
    setListing(null);
    run(action.operation, { ...scope, path, offset })
      .then((result) => {
        if (!cancelled) setListing(result);
      })
      .catch((failure) => {
        if (!cancelled) setError(failure.message);
      })
      .finally(() => {
        if (!cancelled) setBusy(false);
      });
    return () => {
      cancelled = true;
    };
  }, [path, offset, refresh]);
  async function open(entry) {
    if (entry.kind === "directory") {
      setPath(entry.path);
      setOffset(0);
      return;
    }
    setBusy(true);
    setError("");
    try {
      setPreview(
        await run(action.file_browser.read, { ...scope, path: entry.path }),
      );
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }
  function download() {
    const bytes = Uint8Array.from(atob(preview.base64), (c) => c.charCodeAt(0));
    const url = URL.createObjectURL(
      new Blob([bytes], { type: "application/octet-stream" }),
    );
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = preview.name;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <>
      <Button variant="ghost" onClick={back}>
        Back to {backLabel}
      </Button>
      <div className="page-head">
        <h1>{action.file_browser.title || "Files"}</h1>
      </div>
      <Alert>
        {listing?.capabilities?.read_only ? "Read-only browsing. " : ""}
        {listing?.capabilities?.max_file_bytes && (
          <>
            Preview/download limit:{" "}
            {listing.capabilities.max_file_bytes.toLocaleString()} bytes.{" "}
          </>
        )}
        {listing?.capabilities?.symlinks === false &&
          "Symlinks are not followed."}
      </Alert>
      <div className="row-actions my-4">
        <Button
          variant="outline"
          disabled={busy || !path}
          onClick={() => {
            setPath(path.split("/").slice(0, -1).join("/"));
            setOffset(0);
          }}
        >
          Up
        </Button>
        <Button
          variant="outline"
          disabled={busy}
          onClick={() => setRefresh((value) => value + 1)}
        >
          Refresh directory
        </Button>
        <span>/{path}</span>
      </div>
      {error && <Alert variant="destructive">{error}</Alert>}
      {busy && <p role="status">Reading files…</p>}
      {listing && (
        <Card>
          <Table aria-label="Files">
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Type</TableHead>
                <TableHead>Size</TableHead>
                <TableHead>Permissions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {listing.items.map((entry) => (
                <TableRow key={entry.path}>
                  <TableCell>
                    <Button
                      variant="link"
                      disabled={
                        busy || !["file", "directory"].includes(entry.kind)
                      }
                      onClick={() => open(entry)}
                    >
                      {entry.name}
                    </Button>
                  </TableCell>
                  <TableCell>{entry.kind}</TableCell>
                  <TableCell>
                    {entry.kind === "file"
                      ? entry.size > 0 && entry.size < 10000
                        ? "<0.01 MB"
                        : (
                            entry.size /
                            (entry.size >= 1000000000 ? 1000000000 : 1000000)
                          ).toFixed(2) +
                          (entry.size >= 1000000000 ? " GB" : " MB")
                      : "—"}
                  </TableCell>
                  <TableCell>{entry.mode}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {!listing.items.length && <p className="empty">Empty directory.</p>}
          <div className="row-actions p-4">
            <Button
              variant="outline"
              disabled={busy || offset === 0}
              onClick={() => setOffset(listing.previous_offset ?? 0)}
            >
              Previous
            </Button>
            <span>{listing.total} entries</span>
            <Button
              variant="outline"
              disabled={busy || listing.next_offset === null}
              onClick={() => setOffset(listing.next_offset)}
            >
              Next
            </Button>
          </div>
        </Card>
      )}
      {preview && (
        <Card className="detail-body">
          <h2>{preview.path}</h2>
          <Button variant="outline" onClick={download}>
            Download file
          </Button>
          <pre className="overflow-auto whitespace-pre-wrap">
            {preview.text ?? "Binary file; download to view."}
          </pre>
        </Card>
      )}
    </>
  );
}

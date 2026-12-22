import React, { useEffect, useState } from "react";
import { Button } from "../../components/ui/primitives";
import { Diff } from "./configuration-review";

const changeLabels = [
  ["added", "Added"],
  ["changed", "Updated"],
  ["removed", "Removed"],
];

function ChangeNames({ changes, limit = 4 }) {
  const groups = changeLabels.filter(([key]) => changes[key].length > 0);
  if (!groups.length) return <span>Updated</span>;
  return groups.map(([key, label]) => {
    const names = changes[key];
    return (
      <span key={key} className="mr-3 break-words">
        {label} {names.slice(0, limit).join(", ")}
        {names.length > limit && ` and ${names.length - limit} more`}
      </span>
    );
  });
}

export default function ActivationPreview({ api, revision }) {
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [showDiff, setShowDiff] = useState(false);
  const [loadingDiff, setLoadingDiff] = useState(false);
  const endpoint =
    "v1/settings/activation-preview/" + encodeURIComponent(revision);

  useEffect(() => {
    let active = true;
    api(endpoint)
      .then((value) => {
        if (active) setPreview(value);
      })
      .catch((reason) => {
        if (active) setError(reason.message);
      });
    return () => {
      active = false;
    };
  }, [api, endpoint]);

  async function toggleDiff() {
    setError("");
    if (showDiff || preview.effective_diff || preview.source_diff) {
      setShowDiff(!showDiff);
      return;
    }
    setLoadingDiff(true);
    try {
      const value = await api(endpoint + "/diff");
      setPreview(value);
      setShowDiff(true);
    } catch (reason) {
      setError(reason.message);
    } finally {
      setLoadingDiff(false);
    }
  }

  const filesChanged =
    preview && changeLabels.some(([key]) => preview.documents[key].length);
  const diff = preview?.source_diff || preview?.effective_diff;
  return (
    <section
      aria-label="Activation preview"
      className="space-y-2 border-t border-border pt-2 text-sm"
    >
      <h3 className="font-semibold">Pending configuration changes</h3>
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
      {!error && !preview && (
        <p role="status">Comparing active and saved configuration…</p>
      )}
      {preview && (
        <>
          <p className="text-muted-foreground">
            Live revision <code>{preview.active_revision.slice(0, 12)}</code>
            {" · "}Saved revision{" "}
            <code>{preview.saved_revision.slice(0, 12)}</code>
            {preview.saved_at && (
              <>
                {" · "}Saved{" "}
                <time
                  dateTime={new Date(preview.saved_at * 1000).toISOString()}
                >
                  {new Date(preview.saved_at * 1000).toLocaleString()}
                </time>
              </>
            )}
          </p>
          {preview.sections.length ? (
            <ul className="space-y-1">
              {preview.sections.map((section) => (
                <li key={section.section} className="break-words">
                  <strong className="capitalize">
                    {section.section.replaceAll("_", " ")}
                  </strong>{" "}
                  <ChangeNames changes={section} />
                </li>
              ))}
            </ul>
          ) : (
            <p>The effective configuration has no changes.</p>
          )}
          {filesChanged && (
            <p className="text-muted-foreground">
              <strong>Changed files</strong>{" "}
              <ChangeNames changes={preview.documents} limit={Infinity} />
            </p>
          )}
          {(filesChanged || preview.sections.length > 0) && (
            <Button
              variant="outline"
              disabled={loadingDiff}
              aria-expanded={showDiff}
              onClick={toggleDiff}
            >
              {showDiff
                ? "Hide configuration diff"
                : "View full configuration diff"}
            </Button>
          )}
          {showDiff && diff && (
            <>
              <p className="text-muted-foreground">
                The diff can include values stored directly in configuration,
                including credentials.
              </p>
              <Diff
                value={diff}
                truncatedMessage="This diff is truncated. Inspect both revisions before activating."
              />
            </>
          )}
        </>
      )}
    </section>
  );
}

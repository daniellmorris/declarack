import React, { useState } from "react";
import { Alert, Button, Card, Textarea } from "../../components/ui/primitives";
import { Diff } from "./configuration-review";

export default function ConfigurationStorage({
  config,
  api,
  disabled,
  setBusy,
  changed,
  activated,
}) {
  const [review, setReview] = useState(null);
  const [exported, setExported] = useState(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState(null);
  async function run(action) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card className="space-y-3 p-4" aria-label="Configuration storage">
      <h2>Database-managed configuration</h2>
      <p className="text-sm">
        Saved: <code>{config.revision.slice(0, 12)}</code> · Active:{" "}
        <code>{config.active_revision.slice(0, 12)}</code>
      </p>
      <Alert>
        {config.pending_activation
          ? "Saved changes are waiting for activation. Restarting keeps the previous active revision."
          : "Saved configuration is active."}{" "}
        {config.write_back
          ? "Activation also writes documents back to the configured files."
          : "Files are import sources; GUI edits stay in the database."}
      </Alert>
      {config.writeback_pending && (
        <Alert variant="destructive">
          An interrupted write-back needs recovery. Fix source conflicts or
          mount permissions, then retry activation or restart.
        </Alert>
      )}
      <div className="row-actions">
        <Button
          variant="outline"
          disabled={disabled}
          onClick={() =>
            run(async () => {
              setReview(
                await api("v1/settings/import/review", "POST", {
                  revision: config.revision,
                }),
              );
            })
          }
        >
          Review import from files
        </Button>
        <Button
          variant="outline"
          disabled={disabled}
          onClick={() =>
            run(async () => setExported(await api("v1/settings/export")))
          }
        >
          Export documents
        </Button>
        {config.publishable && (
          <Button
            variant="outline"
            disabled={disabled}
            onClick={() =>
              run(async () =>
                setStatus(
                  await api("v1/settings/publish", "POST", {
                    revision: config.revision,
                  }),
                ),
              )
            }
          >
            Publish to source provider
          </Button>
        )}
      </div>
      {review && (
        <section className="space-y-3" aria-label="Configuration import review">
          <h3>Review import from files</h3>
          <p>
            This replaces the saved and active database configuration with the
            configured source. Unsaved browser drafts are not imported.
          </p>
          {review.warnings.map((warning) => (
            <Alert key={warning}>{warning}</Alert>
          ))}
          <Diff value={review.source_diff} />
          <details>
            <summary>Effective merged diff</summary>
            <Diff value={review.effective_diff} />
          </details>
          <details>
            <summary>Imported configuration YAML</summary>
            <Textarea readOnly rows={12} value={review.merged_yaml} />
          </details>
          <Button
            disabled={disabled || review.warnings.length > 0}
            onClick={() =>
              run(async () => {
                await api("v1/settings/import/activate", "POST", {
                  revision: review.revision,
                  digest: review.digest,
                });
                setReview(null);
                await changed();
                await activated();
              })
            }
          >
            Import & activate
          </Button>
          <Button
            variant="outline"
            disabled={disabled}
            onClick={() => setReview(null)}
          >
            Cancel import
          </Button>
        </section>
      )}
      {exported && (
        <details open>
          <summary>
            Saved configuration documents (JSON with original YAML text)
          </summary>
          <Textarea
            aria-label="Exported configuration documents"
            readOnly
            rows={12}
            value={JSON.stringify(exported, null, 2)}
          />
        </details>
      )}
      {status && (
        <Alert>
          {status.message}
          {status.url && (
            <a className="view-link" href={status.url}>
              View publication
            </a>
          )}
        </Alert>
      )}
      {error && (
        <Alert variant="destructive" role="alert">
          {error}
        </Alert>
      )}
    </Card>
  );
}

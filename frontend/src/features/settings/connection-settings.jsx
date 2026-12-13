import React, { useEffect, useState } from "react";
import { Alert, Card } from "../../components/ui/primitives";
import { link } from "../../lib/workspace-route.mjs";

export default function ConnectionSettings({ api, target }) {
  const [connection, setConnection] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api("v1/settings/connections/" + encodeURIComponent(target))
      .then((result) => {
        if (active) setConnection(result);
      })
      .catch((reason) => {
        if (active) setError(reason.message);
      });
    return () => {
      active = false;
    };
  }, [api, target]);
  return (
    <>
      <a className="view-link" href="#/~targets">
        Back to targets
      </a>
      <div className="page-head">
        <h1>Connection settings</h1>
      </div>
      {error && (
        <Alert variant="destructive" role="alert">
          {error}
        </Alert>
      )}
      {!error && !connection && (
        <p role="status">Loading connection settings…</p>
      )}
      {connection && (
        <Card className="space-y-3 p-4">
          <h2>{connection.label}</h2>
          <p className="text-sm text-muted-foreground">
            Target <code>{target}</code> ·{" "}
            {connection.connection.replaceAll("_", " ")}
          </p>
          {connection.pending_activation && (
            <Alert>
              Saved changes are waiting for activation. Connection tests use the
              active revision.
            </Alert>
          )}
          {connection.directory ? (
            connection.sources.length ? (
              <ul className="space-y-2">
                {connection.sources.map((path) => (
                  <li key={path}>
                    <a className="view-link" href={link("settings", path)}>
                      {path}
                    </a>
                  </li>
                ))}
              </ul>
            ) : (
              <p>This target has no definition in the saved configuration.</p>
            )
          ) : (
            <a className="view-link" href="#/settings">
              Open configuration
            </a>
          )}
          {connection.sources.length > 1 && (
            <p className="text-sm text-muted-foreground">
              Files merge in the order shown. Check the later files for
              overrides.
            </p>
          )}
        </Card>
      )}
    </>
  );
}

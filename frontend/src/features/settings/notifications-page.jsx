import React, { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Input,
  Select,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/primitives";
import ConfigurationReview from "./configuration-review";
import ConfirmationDialog from "../../components/ui/confirmation-dialog";

const fresh = () => ({
  label: "",
  provider: "apprise",
  url: { value: "" },
  enabled: true,
});
export default function NotificationsPage({ api, saved, revision }) {
  const [catalog, setCatalog] = useState(null),
    [deliveries, setDeliveries] = useState(null);
  const [id, setId] = useState(""),
    [creating, setCreating] = useState(true),
    [profile, setProfile] = useState(fresh);
  const [path, setPath] = useState("45-notifications.yaml"),
    [dirty, setDirty] = useState(false);
  const [review, setReview] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [status, setStatus] = useState(""),
    [confirm, setConfirm] = useState(false);
  const [check, setCheck] = useState(""),
    [routes, setRoutes] = useState([]);
  function select(data, identifier) {
    const item = data.notifications.find((entry) => entry.id === identifier);
    setId(item?.id || "");
    setCreating(!item);
    setProfile(item ? { ...item.profile } : fresh());
    setPath(
      item?.owners[0] ||
        (data.directory ? "45-notifications.yaml" : data.files[0]),
    );
    setDirty(false);
    setReview(null);
  }
  async function read(identifier = id) {
    const data = await api("v1/settings/notifications");
    setCatalog(data);
    select(data, identifier);
    setDeliveries(await api("v1/notifications"));
    const selected =
      data.checks.find((item) => item.id === check) || data.checks[0];
    setCheck(selected?.id || "");
    setRoutes(selected?.notify || []);
  }
  useEffect(() => {
    read().catch((reason) => setError(reason.message));
  }, []);
  useEffect(() => {
    let cancelled = false;
    const refresh = () =>
      api("v1/notifications")
        .then((data) => {
          if (!cancelled) setDeliveries(data);
        })
        .catch((reason) => {
          if (!cancelled) setError(reason.message);
        });
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [api, revision]);
  async function perform(action) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (reason) {
      setError(reason.message);
    } finally {
      setBusy(false);
    }
  }
  function change(value) {
    setProfile(value);
    setDirty(true);
    setReview(null);
  }
  const item = catalog?.notifications.find((entry) => entry.id === id);
  const active = deliveries?.destinations.find((entry) => entry.id === id);
  async function preview(remove = false) {
    await perform(async () =>
      setReview(
        await api("v1/settings/notifications/review", "POST", {
          revision: catalog.revision,
          id,
          create: creating,
          path,
          profile,
          remove,
        }),
      ),
    );
  }
  return (
    <>
      <div className="page-head">
        <h1>Notifications</h1>
      </div>
      <p className="mb-4 text-muted-foreground">
        Send alerts directly through Apprise. No additional server or Apprise
        account is needed. Use a service URL for any supported provider.
      </p>
      {error && (
        <Alert variant="destructive" role="alert">
          {error}
        </Alert>
      )}
      {status && <Alert role="status">{status}</Alert>}
      {!catalog && !error && <p role="status">Loading notifications…</p>}
      {catalog && (
        <>
          <Card className="space-y-4 p-4">
            <h2>Destinations</h2>
            {!catalog.editable && (
              <Alert>Configuration editing is disabled.</Alert>
            )}
            <label className="grid gap-2">
              Destination
              <Select
                aria-label="Select destination"
                value={creating ? "~new" : id}
                disabled={busy || dirty || Boolean(review)}
                onChange={(event) => select(catalog, event.target.value)}
              >
                <option value="~new">Create destination…</option>
                {catalog.notifications.map((entry) => (
                  <option key={entry.id} value={entry.id}>
                    {entry.profile.label || entry.id}
                  </option>
                ))}
              </Select>
            </label>
            {(item?.owners.length || 0) > 1 ? (
              <Alert>
                Consolidate this destination in one YAML document before
                editing.
              </Alert>
            ) : (
              <>
                <label className="grid gap-2">
                  ID
                  <Input
                    aria-label="Destination ID"
                    value={id}
                    disabled={busy || !creating || !catalog.editable}
                    onChange={(event) => {
                      setId(event.target.value);
                      setDirty(true);
                      setReview(null);
                    }}
                  />
                </label>
                <label className="grid gap-2">
                  Name
                  <Input
                    aria-label="Destination name"
                    value={profile.label || ""}
                    disabled={busy || !catalog.editable}
                    onChange={(event) =>
                      change({ ...profile, label: event.target.value })
                    }
                  />
                </label>
                <label className="grid gap-2">
                  Configuration document
                  <Input
                    aria-label="Notification document"
                    value={path}
                    disabled={
                      busy ||
                      !catalog.directory ||
                      Boolean(item?.owners.length) ||
                      !catalog.editable
                    }
                    onChange={(event) => {
                      setPath(event.target.value);
                      setDirty(true);
                      setReview(null);
                    }}
                  />
                </label>
                <label className="grid gap-2">
                  URL source
                  <Select
                    aria-label="Apprise URL source"
                    value={"file" in profile.url ? "file" : "value"}
                    disabled={busy || !catalog.editable}
                    onChange={(event) =>
                      change({ ...profile, url: { [event.target.value]: "" } })
                    }
                  >
                    <option value="value">Enter Apprise URL</option>
                    <option value="file">Mounted secret file</option>
                  </Select>
                </label>
                <label className="grid gap-2">
                  {"file" in profile.url ? "Mounted URL file" : "Apprise URL"}
                  <Input
                    type={"file" in profile.url ? "text" : "password"}
                    autoComplete="new-password"
                    aria-label={
                      "file" in profile.url ? "Mounted URL file" : "Apprise URL"
                    }
                    value={profile.url.file ?? profile.url.value}
                    disabled={busy || !catalog.editable}
                    onChange={(event) =>
                      change({
                        ...profile,
                        url: {
                          ["file" in profile.url ? "file" : "value"]:
                            event.target.value,
                        },
                      })
                    }
                  />
                </label>
                <p className="text-sm text-muted-foreground">
                  Entered URLs may contain credentials and are stored in
                  configuration history and exports. Mounted-file references
                  keep the URL contents external.
                </p>
                <a
                  className="view-link"
                  href="https://appriseit.com/services/"
                  target="_blank"
                  rel="noreferrer"
                >
                  Provider URL instructions
                </a>
                <label className="flex gap-2">
                  <input
                    type="checkbox"
                    checked={profile.enabled !== false}
                    disabled={busy || !catalog.editable}
                    onChange={(event) =>
                      change({ ...profile, enabled: event.target.checked })
                    }
                  />
                  Enabled
                </label>
                <p>Used by: {item?.references.join(", ") || "No checks"}</p>
                <div className="row-actions">
                  <Button
                    disabled={busy || !dirty || !id || !catalog.editable}
                    onClick={() => preview()}
                  >
                    Validate & review destination
                  </Button>
                  {!creating && (
                    <Button
                      variant="destructive"
                      disabled={
                        busy ||
                        dirty ||
                        !catalog.editable ||
                        Boolean(item?.references.length)
                      }
                      onClick={() => setConfirm(true)}
                    >
                      Remove destination
                    </Button>
                  )}
                  <Button
                    variant="outline"
                    disabled={
                      busy || dirty || Boolean(review) || !active?.enabled
                    }
                    onClick={() =>
                      perform(async () => {
                        const result = await api(
                          "v1/notifications/" +
                            encodeURIComponent(id) +
                            "/test",
                          "POST",
                          {},
                        );
                        setStatus(result.message);
                        setDeliveries(await api("v1/notifications"));
                      })
                    }
                  >
                    Send test to active destination
                  </Button>
                  {(dirty || review) && (
                    <Button
                      variant="outline"
                      disabled={busy}
                      onClick={() => select(catalog, creating ? "~new" : id)}
                    >
                      Discard draft
                    </Button>
                  )}
                </div>
              </>
            )}
          </Card>
          <Card className="my-4 space-y-4 p-4">
            <h2>Check routing</h2>
            <p>
              Send alerts when a check becomes failing and when it recovers.
              Repeated samples and the first healthy result do not send alerts.
            </p>
            {catalog.checks.length ? (
              <>
                <label className="grid gap-2">
                  Check
                  <Select
                    aria-label="Notification check"
                    value={check}
                    disabled={busy || dirty || Boolean(review)}
                    onChange={(event) => {
                      setCheck(event.target.value);
                      setRoutes(
                        catalog.checks.find(
                          (entry) => entry.id === event.target.value,
                        )?.notify || [],
                      );
                    }}
                  >
                    {catalog.checks.map((entry) => (
                      <option key={entry.id} value={entry.id}>
                        {entry.title}
                      </option>
                    ))}
                  </Select>
                </label>
                {catalog.notifications.map((entry) => (
                  <label className="flex gap-2" key={entry.id}>
                    <input
                      type="checkbox"
                      aria-label={"Notify " + (entry.profile.label || entry.id)}
                      checked={routes.includes(entry.id)}
                      disabled={
                        busy || dirty || Boolean(review) || !catalog.editable
                      }
                      onChange={(event) =>
                        setRoutes(
                          event.target.checked
                            ? [...routes, entry.id]
                            : routes.filter((key) => key !== entry.id),
                        )
                      }
                    />
                    {entry.profile.label || entry.id}
                  </label>
                ))}
                <Button
                  disabled={
                    busy ||
                    dirty ||
                    Boolean(review) ||
                    !catalog.editable ||
                    JSON.stringify([...routes].sort()) ===
                      JSON.stringify(
                        [
                          ...(catalog.checks.find((entry) => entry.id === check)
                            ?.notify || []),
                        ].sort(),
                      )
                  }
                  onClick={() =>
                    perform(async () =>
                      setReview(
                        await api(
                          "v1/settings/notifications/routing/review",
                          "POST",
                          { revision: catalog.revision, check, notify: routes },
                        ),
                      ),
                    )
                  }
                >
                  Review check routing
                </Button>
              </>
            ) : (
              <p>No checks configured.</p>
            )}
          </Card>
          {review && (
            <ConfigurationReview
              review={review.review}
              busy={busy || !catalog.editable}
              onCancel={() => setReview(null)}
              onSave={() =>
                perform(async () => {
                  const result = await api("v1/settings/changes/save", "POST", {
                    ...review.draft,
                    digest: review.review.digest,
                  });
                  setStatus(result.message);
                  await read(review.remove ? "~new" : id);
                })
              }
            />
          )}
          {catalog.pending_activation && (
            <Button
              disabled={busy || dirty || Boolean(review)}
              onClick={() =>
                perform(async () => {
                  const result = await api("v1/settings/reload", "POST", {
                    revision: catalog.revision,
                  });
                  await saved();
                  await read();
                  setStatus(result.message);
                })
              }
            >
              Activate configuration
            </Button>
          )}
        </>
      )}
      <h2 className="my-4">Delivery history</h2>
      <p className="mb-4 text-sm text-muted-foreground">
        Delivery retries up to five times. The most recent 100 deliveries are
        shown; 1,000 completed deliveries are retained.
      </p>
      <Card className="overflow-auto">
        <Table aria-label="Notification deliveries">
          <TableHeader>
            <TableRow>
              <TableHead>Time</TableHead>
              <TableHead>Destination</TableHead>
              <TableHead>Event</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Details</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {deliveries?.deliveries.map((row) => (
              <TableRow key={row.id}>
                <TableCell>
                  {new Date(row.created * 1000).toLocaleString()}
                </TableCell>
                <TableCell>{row.destination}</TableCell>
                <TableCell>{row.event}</TableCell>
                <TableCell>
                  {row.status} · {row.attempts} attempts
                </TableCell>
                <TableCell>{row.message}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {deliveries && !deliveries.deliveries.length && (
          <p className="empty">No deliveries yet.</p>
        )}
      </Card>
      {confirm && (
        <ConfirmationDialog
          title="Remove notification destination?"
          onCancel={() => setConfirm(false)}
        >
          <p>Review removal of {id}. Mounted files are retained.</p>
          <div className="row-actions mt-4">
            <Button
              data-dialog-cancel
              variant="outline"
              onClick={() => setConfirm(false)}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                setConfirm(false);
                preview(true);
              }}
            >
              Review removal
            </Button>
          </div>
        </ConfirmationDialog>
      )}
    </>
  );
}

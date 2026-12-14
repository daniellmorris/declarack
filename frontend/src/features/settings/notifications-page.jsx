import { useDraftNavigation } from "../../app/draft-navigation";
import DestinationRouting, {
  CheckIdentity,
  NoChecks,
  NoDestinations,
} from "./destination-routing";
import ActivationNotice from "./activation-notice";
import React, { useEffect, useRef, useState } from "react";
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
import NotificationTemplateEditor from "./notification-template-editor";
import ConfigurationReview from "./configuration-review";
import ConfirmationDialog from "../../components/ui/confirmation-dialog";

const deliveryEventLabels = {
  failing: "Failed",
  healthy: "Recovered",
  test: "Test",
};

const notificationSections = [
  ["destinations", "Destinations"],
  ["routing", "Check routing"],
  ["templates", "Message templates"],
  ["delivery", "Delivery history"],
];

function eligibleSelections(data, selections) {
  return new Map(
    data.notifications.flatMap(({ id }) => {
      const selected = selections
        .get(id)
        ?.filter((key) =>
          data.checks.some(
            (check) => check.id === key && !check.notify.includes(id),
          ),
        );
      return selected?.length ? [[id, selected]] : [];
    }),
  );
}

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
    [confirm, setConfirm] = useState(false),
    [savedRevision, setSavedRevision] = useState(null);
  const [templateDirty, setTemplateDirty] = useState(false);
  const [section, setSection] = useState("destinations");
  const [testId, setTestId] = useState(null);
  const [routingMode, setRoutingMode] = useState("destination");
  const [routingDestination, setRoutingDestination] = useState("");
  const [routingDrafts, setRoutingDrafts] = useState(() => new Map());
  const [routingIssue, setRoutingIssue] = useState(null);
  const alertRef = useRef(null);
  useEffect(() => {
    if (routingIssue) alertRef.current?.focus();
  }, [routingIssue]);
  const routingChecks = routingDrafts.get(routingDestination) || [];
  const bulkReview = review?.destinationRouting;
  const destinationRoutingEndpoint =
    "v1/settings/notifications/destination-routing";
  const testedDelivery =
    testId && deliveries?.deliveries.find((entry) => entry.id === testId);
  const sentTest = testedDelivery?.status === "sent" ? testedDelivery : null;
  const locked = busy || templateDirty;
  const [check, setCheck] = useState(""),
    [routes, setRoutes] = useState([]);
  const savedRoutes =
    catalog?.checks.find((entry) => entry.id === check)?.notify || [];
  const routingDirty =
    routingDrafts.size > 0 ||
    JSON.stringify([...routes].sort()) !==
      JSON.stringify([...savedRoutes].sort());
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
  }
  function loadCatalog(data, identifier) {
    setCatalog(data);
    select(data, identifier);
    const selected =
      data.checks.find((item) => item.id === check) || data.checks[0];
    setCheck(selected?.id || "");
    setRoutes(selected?.notify || []);
  }
  async function read(identifier = id, selections = new Map()) {
    const data = await api("v1/settings/notifications");
    loadCatalog(data, identifier);
    setReview(null);
    setRoutingDrafts(eligibleSelections(data, selections));
    setRoutingIssue(null);
    setRoutingDestination((destination) =>
      data.notifications.some((entry) => entry.id === destination)
        ? destination
        : "",
    );
    setDeliveries(await api("v1/notifications"));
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
  function changeRoutingSelection(selected) {
    const next = new Map(routingDrafts);
    if (selected.length) next.set(routingDestination, selected);
    else next.delete(routingDestination);
    setRoutingDrafts(next);
    setRoutingIssue(null);
  }
  async function runRouting(action) {
    await perform(async () => {
      setRoutingIssue(null);
      try {
        await action();
      } catch (reason) {
        const stale =
          reason.status === 409 &&
          reason.message.startsWith("Configuration changed");
        setRoutingIssue({
          message: stale
            ? "Configuration changed since you opened routing. Refresh to review your remaining selections."
            : reason.message,
          stale,
        });
      }
    });
  }
  async function reviewRouting(data, checks) {
    const selection = {
      revision: data.revision,
      destination: routingDestination,
      checks,
    };
    const review = await api(
      destinationRoutingEndpoint + "/review",
      "POST",
      selection,
    );
    setReview({ review, destinationRouting: selection });
  }
  async function refreshRouting() {
    let data;
    try {
      data = await api("v1/settings/notifications");
    } catch (reason) {
      setRoutingIssue({ message: reason.message, stale: true });
      return;
    }
    const selections = eligibleSelections(data, routingDrafts);
    const checks = selections.get(routingDestination);
    loadCatalog(data, id);
    setSavedRevision(null);
    setStatus("");
    setRoutingDrafts(selections);
    if (!data.notifications.some(({ id }) => id === routingDestination)) {
      setRoutingDestination("");
      setReview(null);
      setRoutingIssue({
        message: "This destination was removed. Choose another destination.",
      });
    } else if (!data.editable || !checks?.length) {
      setReview(null);
      setRoutingIssue({
        message: data.editable
          ? "None of the selected checks still need this route. Choose checks to continue."
          : "Configuration editing was disabled. You can still inspect existing routes.",
      });
    } else {
      try {
        await reviewRouting(data, checks);
      } catch (reason) {
        setReview(null);
        throw reason;
      }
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
  const routingNotice = routingIssue && (
    <Alert
      ref={alertRef}
      tabIndex={-1}
      variant="destructive"
      role="alert"
      className="space-y-2"
    >
      <p>{routingIssue.message}</p>
      {routingIssue.stale && (
        <Button
          variant="outline"
          disabled={busy}
          onClick={() => runRouting(refreshRouting)}
        >
          Refresh and review again
        </Button>
      )}
    </Alert>
  );
  useDraftNavigation(dirty || templateDirty || routingDirty || Boolean(review));
  return (
    <>
      <div className="page-head">
        <h1>Notifications</h1>
        {section === "destinations" && catalog?.editable && (
          <Button asChild>
            <a href="#/settings/~notifications/~new">Set up destination</a>
          </Button>
        )}
      </div>
      <nav
        aria-label="Notification settings"
        className="mb-4 flex flex-wrap gap-2"
      >
        {notificationSections
          .filter(([key]) => key !== "templates" || catalog?.template_contract)
          .map(([key, title]) => (
            <Button
              key={key}
              type="button"
              variant={section === key ? "default" : "outline"}
              aria-pressed={section === key}
              disabled={routingDirty && section !== key}
              onClick={() => setSection(key)}
            >
              {title}
            </Button>
          ))}
      </nav>
      <Card
        hidden={
          section !== "destinations" ||
          Boolean(catalog?.notifications.length) ||
          !catalog?.editable
        }
        className="mb-4 space-y-4 p-4"
      >
        <h2>Set up your first alert</h2>
        <p>
          Add a destination and activate it. Send a test to verify delivery,
          then use Check routing to choose which checks send alerts. Declarack
          sends directly to your service without an additional server or Apprise
          account.
        </p>
        <details>
          <summary className="cursor-pointer font-medium">
            Setup instructions
          </summary>
          <p>
            Apprise is already included in Declarack. A destination URL is a
            compact way to describe your service, its credentials and who
            receives the message. It is not the address of an Apprise server,
            and you do not need to open it in a browser.
          </p>
          <ol className="list-decimal space-y-2 pl-5 text-sm">
            <li>
              Choose a service you use, such as Telegram, Discord or email, and
              get its bot token, webhook or email login details.
            </li>
            <li>
              Choose Set up destination for guided service forms, or enter an
              Apprise URL below. Choose an ID such as <code>my-phone</code>,
              give it a name, and enter your destination URL using the examples.
            </li>
            <li>
              Select <strong>Validate &amp; review destination</strong>, save
              the reviewed configuration, then select{" "}
              <strong>Activate saved changes</strong>.
            </li>
            <li>
              Select <strong>Send test to active destination</strong> and check
              delivery history. Then select a check and its destinations under
              <strong> Check routing</strong>, review and save the routing, and
              activate again.
            </li>
          </ol>
          <details>
            <summary className="cursor-pointer font-medium">
              Examples and where to get your details
            </summary>
            <div className="mt-4 space-y-4 text-sm">
              <p>
                These examples contain placeholders. Replace them with your own
                details. You only need an account with the service you choose.
              </p>
              <div className="space-y-2">
                <h3 className="font-medium">Telegram</h3>
                <p>
                  Create a bot with Telegram’s BotFather, copy its token, and
                  send the bot a message. Use your chat ID as the recipient.
                </p>
                <code className="block break-all rounded border border-border p-2">
                  tgram://BOT_TOKEN/CHAT_ID
                </code>
                <a
                  className="view-link"
                  href="https://appriseit.com/services/telegram/"
                  target="_blank"
                  rel="noreferrer"
                >
                  Telegram token and chat ID instructions
                </a>
              </div>
              <div className="space-y-2">
                <h3 className="font-medium">Discord</h3>
                <p>
                  Create a webhook for your Discord channel. Its copied webhook
                  link contains the webhook ID and token; put those in this
                  format.
                </p>
                <code className="block break-all rounded border border-border p-2">
                  discord://WEBHOOK_ID/WEBHOOK_TOKEN
                </code>
                <a
                  className="view-link"
                  href="https://appriseit.com/services/discord/"
                  target="_blank"
                  rel="noreferrer"
                >
                  Discord webhook instructions
                </a>
              </div>
              <div className="space-y-2">
                <h3 className="font-medium">Email</h3>
                <p>
                  Use your existing email provider’s SMTP settings and login or
                  app password. You do not need to host a mail server. Set the
                  sender and recipient to the addresses you want to use.
                </p>
                <code className="block break-all rounded border border-border p-2">
                  mailtos://USERNAME:PASSWORD@smtp.example.com/recipient@example.com?from=sender@example.com
                </code>
                <a
                  className="view-link"
                  href="https://appriseit.com/services/email/"
                  target="_blank"
                  rel="noreferrer"
                >
                  Email provider and SMTP instructions
                </a>
              </div>
              <p>
                URL-encode special characters in credentials, such as %40 for @.
                Keep the completed URL private: it can contain a password or
                token.
              </p>
            </div>
          </details>
        </details>
      </Card>
      {error && (
        <Alert variant="destructive" role="alert">
          {error}
        </Alert>
      )}
      <ActivationNotice
        api={api}
        message={status}
        revision={
          savedRevision ||
          (catalog?.pending_activation ? catalog.revision : null)
        }
        disabled={locked || dirty || routingDirty || Boolean(review)}
        onActivate={(revision) =>
          perform(async () => {
            const result = await api("v1/settings/reload", "POST", {
              revision,
            });
            setSavedRevision(null);
            await saved();
            await read();
            setStatus(result.message);
          })
        }
      />
      {!catalog && !error && <p role="status">Loading notifications…</p>}
      {catalog && (
        <>
          <Card hidden={section !== "destinations"} className="space-y-4 p-4">
            <h2>Destinations</h2>
            {!catalog.editable && (
              <Alert>Configuration editing is disabled.</Alert>
            )}
            <label className="grid gap-2">
              Destination
              <Select
                aria-label="Select destination"
                value={creating ? "~new" : id}
                disabled={locked || dirty || Boolean(review)}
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
                    disabled={locked || !creating || !catalog.editable}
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
                    disabled={locked || !catalog.editable}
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
                      locked ||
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
                    disabled={locked || !catalog.editable}
                    onChange={(event) =>
                      change({ ...profile, url: { [event.target.value]: "" } })
                    }
                  >
                    <option value="value">Enter destination URL</option>
                    <option value="file">Mounted secret file</option>
                  </Select>
                </label>
                <label className="grid gap-2">
                  {"file" in profile.url
                    ? "Mounted URL file"
                    : "Destination URL (Apprise format)"}
                  <Input
                    type={"file" in profile.url ? "text" : "password"}
                    autoComplete="new-password"
                    aria-describedby="notification-url-help"
                    placeholder={
                      "file" in profile.url
                        ? "/run/secrets/notification_url"
                        : "Service URL with your credentials and recipient"
                    }
                    aria-label={
                      "file" in profile.url ? "Mounted URL file" : "Apprise URL"
                    }
                    value={profile.url.file ?? profile.url.value}
                    disabled={locked || !catalog.editable}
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
                <p
                  id="notification-url-help"
                  className="text-sm text-muted-foreground"
                >
                  Enter the destination’s details in Apprise format, not an
                  Apprise server address. The mounted-file option is optional
                  and reads the same URL from an existing secret file. Entered
                  URLs may contain credentials and are stored in configuration
                  history and exports. Mounted-file references keep the URL
                  contents external.
                </p>
                <a
                  className="view-link"
                  href="https://appriseit.com/services/"
                  target="_blank"
                  rel="noreferrer"
                >
                  All supported services and URL formats
                </a>
                <label className="flex gap-2">
                  <input
                    type="checkbox"
                    checked={profile.enabled !== false}
                    disabled={locked || !catalog.editable}
                    onChange={(event) =>
                      change({ ...profile, enabled: event.target.checked })
                    }
                  />
                  Enabled
                </label>
                <p>Used by: {item?.references.join(", ") || "No checks"}</p>
                <div className="row-actions">
                  <Button
                    disabled={locked || !dirty || !id || !catalog.editable}
                    onClick={() => preview()}
                  >
                    Validate & review destination
                  </Button>
                  {!creating && (
                    <Button
                      variant="destructive"
                      disabled={
                        locked ||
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
                      locked || dirty || Boolean(review) || !active?.enabled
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
                        setStatus("");
                        setTestId(result.id);
                        setDeliveries(await api("v1/notifications"));
                        setSection("delivery");
                      })
                    }
                  >
                    Send test to active destination
                  </Button>
                  {(dirty || review) && !templateDirty && (
                    <Button
                      variant="outline"
                      disabled={locked}
                      onClick={() => {
                        select(catalog, creating ? "~new" : id);
                        setReview(null);
                      }}
                    >
                      Discard draft
                    </Button>
                  )}
                </div>
              </>
            )}
          </Card>
          <div hidden={section !== "templates"}>
            {catalog.template_contract && (
              <NotificationTemplateEditor
                catalog={catalog}
                api={api}
                blocked={busy || dirty || Boolean(review)}
                onDirty={setTemplateDirty}
                onReview={setReview}
                onDiscard={() => setReview(null)}
              />
            )}
          </div>
          <Card
            hidden={section !== "routing" || Boolean(bulkReview)}
            className="my-4 space-y-4 p-4"
          >
            <h2>Check routing</h2>
            {catalog.managed && !catalog.demo && (
              <div
                className="row-actions"
                aria-label="Routing mode"
                role="group"
              >
                <Button
                  variant={
                    routingMode === "destination" ? "default" : "outline"
                  }
                  aria-pressed={routingMode === "destination"}
                  disabled={locked || dirty || routingDirty || Boolean(review)}
                  onClick={() => setRoutingMode("destination")}
                >
                  By destination
                </Button>
                <Button
                  variant={routingMode === "check" ? "default" : "outline"}
                  aria-pressed={routingMode === "check"}
                  disabled={locked || dirty || routingDirty || Boolean(review)}
                  onClick={() => setRoutingMode("check")}
                >
                  By check
                </Button>
              </div>
            )}
            <p>
              Send alerts when a check becomes failing and when it recovers.
              Repeated samples and the first healthy result do not send alerts.
            </p>
            {!bulkReview && routingNotice}
            {catalog.managed &&
            !catalog.demo &&
            routingMode === "destination" ? (
              <DestinationRouting
                catalog={catalog}
                destination={routingDestination}
                selected={routingChecks}
                draftCount={routingDrafts.size}
                disabled={locked || dirty || Boolean(review)}
                onDestination={(destination) => {
                  setRoutingDestination(destination);
                  setRoutingIssue(null);
                }}
                onSelection={changeRoutingSelection}
                onDiscard={() => {
                  setRoutingDrafts(new Map());
                  setRoutingIssue(null);
                }}
                onReview={() =>
                  runRouting(() => reviewRouting(catalog, routingChecks))
                }
              />
            ) : !catalog.notifications.length ? (
              <>
                <NoDestinations editable={catalog.editable} />
                {!catalog.checks.length && <NoChecks catalog={catalog} />}
              </>
            ) : catalog.checks.length ? (
              <>
                <label className="grid gap-2">
                  Check
                  <Select
                    aria-label="Notification check"
                    value={check}
                    disabled={
                      locked || dirty || routingDirty || Boolean(review)
                    }
                    onChange={(event) => {
                      setCheck(event.target.value);
                      setRoutes(
                        catalog.checks.find(
                          (entry) => entry.id === event.target.value,
                        )?.notify || [],
                      );
                    }}
                  >
                    {!check && <option value="">Choose a check…</option>}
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
                        locked || dirty || Boolean(review) || !catalog.editable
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
                    locked ||
                    dirty ||
                    Boolean(review) ||
                    !catalog.editable ||
                    !check ||
                    !routingDirty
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
                {routingDirty && (
                  <Button
                    variant="outline"
                    disabled={locked || Boolean(review)}
                    onClick={() => setRoutes(savedRoutes)}
                  >
                    Discard routing draft
                  </Button>
                )}
              </>
            ) : (
              <NoChecks catalog={catalog} />
            )}
          </Card>
          {review && (
            <ConfigurationReview
              review={review.review}
              busy={busy || !catalog.editable}
              focusHeading={Boolean(bulkReview)}
              saveBlocked={Boolean(bulkReview && routingIssue?.stale)}
              actionNotice={bulkReview && routingNotice}
              onCancel={() => {
                setReview(null);
                if (!routingIssue?.stale) setRoutingIssue(null);
              }}
              onSave={() => {
                const save = async () => {
                  const result = bulkReview
                    ? await api(destinationRoutingEndpoint + "/save", "POST", {
                        ...bulkReview,
                        digest: review.review.digest,
                      })
                    : await api("v1/settings/changes/save", "POST", {
                        ...review.draft,
                        digest: review.review.digest,
                      });
                  setStatus(result.message);
                  setSavedRevision(result.local ? result.revision : null);
                  const remaining = new Map(routingDrafts);
                  if (bulkReview) remaining.delete(bulkReview.destination);
                  setReview(null);
                  if (bulkReview) setRoutingDrafts(remaining);
                  await read(review.remove ? "~new" : id, remaining);
                };
                return bulkReview ? runRouting(save) : perform(save);
              }}
            >
              {review.destinationRouting && (
                <div className="space-y-2 text-sm">
                  <p>
                    Add{" "}
                    <strong>
                      {catalog.notifications.find(
                        (entry) =>
                          entry.id === review.destinationRouting.destination,
                      )?.profile.label || review.destinationRouting.destination}
                    </strong>{" "}
                    to these checks. Existing destinations stay assigned.
                  </p>
                  <ul className="list-disc space-y-1 pl-5">
                    {review.review.sections
                      .find((section) => section.section === "checks")
                      ?.changed.map((key) => (
                        <li key={key}>
                          <CheckIdentity
                            check={catalog.checks.find(
                              (entry) => entry.id === key,
                            )}
                          />
                        </li>
                      ))}
                  </ul>
                </div>
              )}
            </ConfigurationReview>
          )}
        </>
      )}
      <section hidden={section !== "delivery"}>
        <h2 className="my-4">Delivery history</h2>
        {testId && !testedDelivery && (
          <p role="status">Test queued. The result will appear here.</p>
        )}
        {sentTest && catalog?.editable && (
          <Alert className="mb-4 space-y-2">
            <p>
              Test delivered to{" "}
              {catalog.notifications.find(
                (entry) => entry.id === sentTest.destination,
              )?.profile.label || sentTest.destination}
              .
            </p>
            <Button
              variant="outline"
              disabled={locked || dirty || routingDirty || Boolean(review)}
              onClick={() => {
                setRoutingDestination(sentTest.destination);
                setRoutingMode("destination");
                setSection("routing");
              }}
            >
              Choose which checks send alerts
            </Button>
          </Alert>
        )}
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
                  <TableCell>
                    {deliveries.destinations.find(
                      ({ id }) => id === row.destination,
                    )?.label || row.destination}
                  </TableCell>
                  <TableCell>
                    {deliveryEventLabels[row.event] || row.event}
                  </TableCell>
                  <TableCell>
                    {row.status} · {row.attempts} attempts
                  </TableCell>
                  <TableCell>
                    {row.message}
                    <details className="mt-2">
                      <summary className="cursor-pointer">Message</summary>
                      <p className="mt-2 break-all">{row.title}</p>
                      <pre className="whitespace-pre-wrap break-all text-xs">
                        {row.body}
                      </pre>
                    </details>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {deliveries && !deliveries.deliveries.length && (
            <p className="empty">No deliveries yet.</p>
          )}
        </Card>
      </section>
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

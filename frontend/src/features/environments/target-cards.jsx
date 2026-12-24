import FormattedValue from "../../components/ui/formatted-value";
import { link as workspaceLink } from "../../lib/workspace-route.mjs";
import { loadRecord } from "../../lib/load-status.mjs";
import { useReportLoads } from "../../app/page-load-status";
import { SummaryPanels } from "../resources/resource-summary";
import React, { useEffect, useMemo, useState } from "react";
import { ArrowUpRight, Search, Server } from "lucide-react";
import {
  Alert,
  Badge,
  Button,
  Card,
  Input,
} from "../../components/ui/primitives";
import {
  collectEnvironment,
  createLimiter,
  summaryViews,
} from "../../lib/environment-summary.mjs";

export function EnvironmentCard({
  target,
  api,
  evaluate,
  link,
  display,
  revision,
  limit,
  canManageConnections,
}) {
  const [sections, setSections] = useState({});
  const [connectionTest, setConnectionTest] = useState(null);
  async function testConnection() {
    setConnectionTest({ busy: true });
    try {
      const result = await api(
        "v1/settings/connections/" + encodeURIComponent(target.id) + "/test",
        "POST",
        {},
      );
      setConnectionTest({
        message: result.message || "Active connection passed.",
      });
    } catch (error) {
      setConnectionTest({ message: error.message, failed: true });
    }
  }
  const views = summaryViews(target);
  useEffect(() => {
    const controller = new AbortController();
    setSections(
      Object.fromEntries(
        views.map((feature) => [feature.id, { state: "loading" }]),
      ),
    );
    collectEnvironment(target, {
      api,
      evaluate,
      limit,
      signal: controller.signal,
      update: (id, section) =>
        setSections((previous) => ({ ...previous, [id]: section })),
    });
    return () => controller.abort();
  }, [target, revision, api, limit, evaluate]);
  useReportLoads(
    views.map((feature) =>
      loadRecord(
        { target: target.id, label: target.label, source: feature.title },
        sections[feature.id] || { state: "loading" },
      ),
    ),
  );
  const failedViews = views.filter(
    (view) => sections[view.id]?.state === "error",
  );
  const noSummary = !views.length;
  const enabled = new Set(target.views.map((feature) => feature.id));
  return (
    <Card className="environment-card" aria-label={target.label}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <Server className="size-4 text-primary" aria-hidden="true" />
            <h2 className="truncate">{target.label}</h2>
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            {target.id} · {target.provider.replaceAll("_", " ")}
          </p>
        </div>
      </div>
      {failedViews.length > 0 && (
        <Alert variant="destructive">
          Could not load {failedViews.map((view) => view.title).join(", ")}.
          {failedViews.map((view) => (
            <p key={view.id} className="break-words text-sm">
              {sections[view.id].error}
            </p>
          ))}
          {canManageConnections && (
            <div className="mt-3 space-y-2">
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" asChild>
                  <a href={workspaceLink("settings", "~connection", target.id)}>
                    View connection settings
                  </a>
                </Button>
                <Button
                  variant="outline"
                  onClick={testConnection}
                  disabled={connectionTest?.busy}
                >
                  {connectionTest?.busy ? "Testing connection…" : "Test again"}
                </Button>
              </div>
              {connectionTest?.message && (
                <p role={connectionTest.failed ? "alert" : "status"}>
                  {connectionTest.message}
                </p>
              )}
            </div>
          )}
        </Alert>
      )}
      <div className="environment-metrics">
        {target.views.flatMap((feature) =>
          (sections[feature.id]?.cards || []).map((card, index) => {
            const featureId = enabled.has(card.view || feature.id)
              ? card.view || feature.id
              : feature.id;
            return (
              <a
                className="environment-metric"
                href={link(target.id, featureId)}
                key={feature.id + index}
              >
                <span>{card.label}</span>
                <strong
                  className={
                    card.tone === "destructive" ? "text-destructive" : ""
                  }
                >
                  <FormattedValue value={card.value} format={card.format} />
                </strong>
                {card.caption && <small>{display(card.caption)}</small>}
              </a>
            );
          }),
        )}
      </div>
      {noSummary && (
        <p className="text-sm text-muted-foreground">
          Open a target or shared workflow to collect on-demand data.
        </p>
      )}
      {target.views.map((feature) => (
        <SummaryPanels
          key={feature.id}
          panels={sections[feature.id]?.panels || []}
          target={target}
          compact
        />
      ))}
      <div className="flex flex-wrap gap-1.5" aria-label="Target views">
        {target.views.map((feature) => (
          <a
            className="environment-feature"
            key={feature.id}
            href={link(target.id, feature.id)}
          >
            {feature.title}
          </a>
        ))}
      </div>
      <div className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
        <div className="flex gap-2">
          {canManageConnections && failedViews.length === 0 && (
            <Button asChild variant="outline">
              <a href={workspaceLink("settings", "~connection", target.id)}>
                Edit connection
              </a>
            </Button>
          )}
          <Button asChild variant="outline">
            <a href={link(target.id, target.pages?.[0]?.id)}>
              Open target
              <ArrowUpRight aria-hidden="true" />
            </a>
          </Button>
        </div>
      </div>
    </Card>
  );
}

export default function Environments({
  targets,
  api,
  evaluate,
  link,
  display,
  revision,
  title = "Targets",
  canManageConnections = false,
}) {
  const [search, setSearch] = useState("");
  const limit = useMemo(() => createLimiter(4), []);
  // Keep cards mounted while filtering so search does not trigger new collection.
  const matches = (target) =>
    [target.id, target.label, target.provider.replaceAll("_", " ")].some(
      (value) => value.toLowerCase().includes(search.toLowerCase()),
    );
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{title}</h1>
          <p className="mt-2 text-sm text-muted-foreground">
            Your Docker, Swarm, and connected workspaces in one place.
          </p>
        </div>
        <Badge>{targets.length} configured</Badge>
      </div>
      <div className="mb-4 flex max-w-md items-center gap-2">
        <Search className="size-4 text-muted-foreground" aria-hidden="true" />
        <Input
          aria-label="Search targets"
          placeholder="Search targets…"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
      </div>
      <div className="environments-grid">
        {targets.map((target) => (
          <div key={target.id} hidden={!matches(target)}>
            <EnvironmentCard
              {...{
                target,
                api,
                evaluate,
                link,
                display,
                revision,
                limit,
                canManageConnections,
              }}
            />
          </div>
        ))}
      </div>
      {!targets.some(matches) && (
        <p className="empty">No targets match your search.</p>
      )}
    </>
  );
}

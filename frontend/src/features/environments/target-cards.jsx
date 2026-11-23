import { SummaryPanels } from "../resources/resource-summary";
import React, { useEffect, useMemo, useState } from "react";
import { ArrowUpRight, RefreshCw, Search, Server } from "lucide-react";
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
  environmentStatus,
} from "../../lib/environment-summary.mjs";

export function EnvironmentCard({
  target,
  api,
  evaluate,
  link,
  display,
  revision,
  limit,
}) {
  const [refresh, setRefresh] = useState(0);
  const [sections, setSections] = useState({});
  useEffect(() => {
    const controller = new AbortController();
    const features = target.features.filter(
      (feature) =>
        feature.environment &&
        !feature.manual &&
        !Object.keys(feature.inputs || {}).length,
    );
    setSections(
      Object.fromEntries(
        features.map((feature) => [feature.id, { state: "loading" }]),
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
  }, [target, revision, refresh, api, limit, evaluate]);
  const status = environmentStatus(sections);
  const values = Object.values(sections);
  const checked = values
    .filter((section) => section.checked)
    .map((section) => section.checked)
    .sort((a, b) => b - a)[0];
  const enabled = new Set(target.features.map((feature) => feature.id));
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
        <Badge
          variant={
            status === "Unavailable"
              ? "destructive"
              : status === "Loaded"
                ? "active"
                : "muted"
          }
        >
          {status}
        </Badge>
      </div>
      <div className="environment-metrics">
        {target.features.flatMap((feature) =>
          (sections[feature.id]?.cards || []).map((card, index) => {
            const featureId = enabled.has(card.feature || feature.id)
              ? card.feature || feature.id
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
                  {display(card.value)}
                </strong>
                {card.caption && <small>{display(card.caption)}</small>}
              </a>
            );
          }),
        )}
      </div>
      {status === "Checking" && (
        <p role="status" className="text-sm text-muted-foreground">
          Collecting target summaries…
        </p>
      )}
      {status === "No summary" && (
        <p className="text-sm text-muted-foreground">
          No automatic summary is configured. Open the workspace to use its
          features.
        </p>
      )}
      {target.features
        .filter((feature) => sections[feature.id]?.error)
        .map((feature) => (
          <Alert variant="destructive" key={feature.id}>
            {feature.title}: {sections[feature.id].error}
          </Alert>
        ))}
      {target.features.map((feature) => (
        <SummaryPanels
          key={feature.id}
          panels={sections[feature.id]?.panels || []}
          target={target}
          compact
        />
      ))}
      <div className="flex flex-wrap gap-1.5" aria-label="Target features">
        {target.features.map((feature) => (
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
        <small className="text-xs text-muted-foreground">
          {checked ? "Checked " + checked.toLocaleTimeString() : "Not checked"}{" "}
          · on demand
        </small>
        <div className="flex gap-2">
          <Button
            variant="ghost"
            disabled={status === "Checking"}
            onClick={() => setRefresh((value) => value + 1)}
            aria-label={"Refresh " + target.label}
          >
            <RefreshCw />
          </Button>
          <Button asChild variant="outline">
            <a href={link(target.id, target.features[0]?.id)}>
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
      <Alert className="mb-4">
        Summaries are snapshots collected when you open or refresh this page.
        Loaded means the configured summary requests succeeded, not that every
        workload is healthy.
      </Alert>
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
              {...{ target, api, evaluate, link, display, revision, limit }}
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

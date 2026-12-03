import FormattedValue from "../../components/ui/formatted-value";
import { loadRecord } from "../../lib/load-status.mjs";
import { useReportLoads } from "../../app/page-load-status";
import { SummaryPanels } from "../resources/resource-summary";
import React, { useEffect, useMemo, useState } from "react";
import { ArrowUpRight, Search, Server } from "lucide-react";
import { Badge, Button, Card, Input } from "../../components/ui/primitives";
import {
  collectEnvironment,
  createLimiter,
  summaryFeatures,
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
  const [sections, setSections] = useState({});
  const features = summaryFeatures(target);
  useEffect(() => {
    const controller = new AbortController();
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
  }, [target, revision, api, limit, evaluate]);
  useReportLoads(
    features.map((feature) =>
      loadRecord(
        { target: target.id, label: target.label, source: feature.title },
        sections[feature.id] || { state: "loading" },
      ),
    ),
  );
  const noSummary = !features.length;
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
        <div className="flex gap-2">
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

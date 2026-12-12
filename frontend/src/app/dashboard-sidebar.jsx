import React from "react";
import { pageLink } from "../lib/page-placement.mjs";
import { Box, ChevronRight, LayoutDashboard, Server } from "lucide-react";
import { Select } from "../components/ui/primitives";
import { useWorkspaceLink } from "./workspace-navigation";
import FeatureIcon from "../components/ui/feature-icon";

function TargetNavigation({ target, active, feature, link }) {
  const groups = new Map();
  for (const entry of target.pages || []) {
    const group = entry.group || "Workspace";
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push(entry);
  }
  return (
    <details
      className="target-drawer"
      open={active || undefined}
      key={target.id}
    >
      <summary>
        <ChevronRight className="size-4 drawer-chevron" aria-hidden="true" />
        <Server className="size-4" aria-hidden="true" />
        <span className="truncate">{target.label}</span>
      </summary>
      {[...groups].map(([group, entries]) => (
        <div className="nav-group" key={group}>
          <div className="nav-label">{group}</div>
          {entries.map((entry) => (
            <a
              key={entry.id}
              href={link(target.id, entry.id)}
              aria-current={
                active && entry.id === feature?.id ? "page" : undefined
              }
            >
              <FeatureIcon name={entry.icon} />
              {entry.title}
            </a>
          ))}
        </div>
      ))}
    </details>
  );
}

export default function DashboardSidebar({
  rootEnvironment,
  settings,
  pages,
  environment,
  globalPage,
  settingsPage,
  selected,
  environments,
  targets,
  batches,
  feature,
}) {
  const link = useWorkspaceLink();
  const scope = environment?.id || "root";
  const scopedTargets = targets.filter((target) =>
    environment?.targets.includes(target.id),
  );
  // Direct target bookmarks remain usable without silently choosing an environment.
  if (!globalPage && !scopedTargets.some((target) => target.id === selected.id))
    scopedTargets.push(selected);
  const builtins = {
    environments: ["Environments", "#/environments"],
    targets: ["Targets", "#/~targets"],
    checks: ["Checks", "#/~checks"],
    operations: ["Operations", "#/~runs"],
    settings: ["Settings", "#/settings/~overview"],
  };
  return (
    <aside className="sidebar">
      <a className="brand" href="#/environments/root">
        <span className="brand-mark">
          <Box className="size-4" aria-hidden="true" />
        </span>
        <span>
          Decla<span className="text-primary">rack</span>
        </span>
      </a>
      <label className="target-select">
        Environment
        <Select
          aria-label="Select environment"
          value={environment?.id || ""}
          onChange={(event) => {
            location.hash =
              "#/environments/" + encodeURIComponent(event.target.value);
          }}
        >
          <option value="" disabled>
            Select environment…
          </option>
          {environments.map((entry) => (
            <option key={entry.id} value={entry.id}>
              {entry.label}
            </option>
          ))}
        </Select>
      </label>
      <div className="context">
        <Server className="size-4 shrink-0 text-primary" aria-hidden="true" />
        <div className="min-w-0">
          <strong>{environment?.label || "Direct target"}</strong>
          <small>
            {environment
              ? environment.targets.length + " targets"
              : selected.label}
          </small>
        </div>
      </div>
      <nav aria-label="Workspace">
        <a href="#/environments/root">
          <LayoutDashboard className="size-4" />
          {rootEnvironment?.label || "Home"}
        </a>
        {scope !== "root" && (
          <a
            href={"#/environments/" + encodeURIComponent(scope)}
            aria-current={
              globalPage &&
              !location.hash.includes("/pages/") &&
              !location.hash.includes("/batches/")
                ? "page"
                : undefined
            }
          >
            <LayoutDashboard className="size-4" />
            Overview
          </a>
        )}
        {(environment?.navigation || []).map((entry) => {
          if (entry.item === "settings" && !settings) return null;
          const [title, href] = entry.item
            ? builtins[entry.item]
            : entry.page
              ? [
                  pages.find((page) => page.id === entry.page)?.title,
                  pageLink(entry.page, scope),
                ]
              : [
                  batches.find((batch) => batch.id === entry.batch)?.title,
                  "#/environments/" +
                    encodeURIComponent(scope) +
                    "/batches/" +
                    encodeURIComponent(entry.batch),
                ];
          return (
            <React.Fragment
              key={JSON.stringify([entry.item, entry.page, entry.batch])}
            >
              {entry.group && <div className="nav-label">{entry.group}</div>}
              <a
                href={href}
                aria-current={
                  location.hash === href
                    ? "page"
                    : entry.item === "settings" && settingsPage
                      ? "location"
                      : undefined
                }
              >
                <FeatureIcon
                  name={
                    entry.batch
                      ? "terminal"
                      : entry.item === "settings"
                        ? "settings"
                        : "dashboard"
                  }
                />
                {entry.label || title}
              </a>
            </React.Fragment>
          );
        })}
        {scopedTargets.length > 0 && <div className="nav-label">Targets</div>}
        {scopedTargets.map((target) => (
          <TargetNavigation
            key={JSON.stringify([
              scope,
              target.id,
              !globalPage && selected.id === target.id,
            ])}
            target={target}
            active={!globalPage && selected.id === target.id}
            {...{ feature, link }}
          />
        ))}
      </nav>
    </aside>
  );
}

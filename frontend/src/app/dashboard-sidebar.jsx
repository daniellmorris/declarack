import React from "react";
import { pageLink } from "../lib/page-placement.mjs";
import { Box, LayoutDashboard, Server } from "lucide-react";
import { Select } from "../components/ui/primitives";
import { link } from "../lib/workspace-route.mjs";
import FeatureIcon from "../components/ui/feature-icon";

export default function DashboardSidebar({
  navigation,
  rootEnvironment,
  settings,
  pages,
  environmentPageRoute,
  environment,
  globalPage,
  selected,
  environments,
  targets,
  batches,
  settingsPage,
  feature,
}) {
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
      <div className="context">
        <Server className="size-4 shrink-0 text-primary" aria-hidden="true" />
        <div className="min-w-0">
          <strong>
            {environmentPageRoute
              ? environment?.label || "Environment"
              : globalPage
                ? environment?.label || "Home"
                : selected.label}
          </strong>
          <small>
            {globalPage
              ? environments.length +
                " environments · " +
                targets.length +
                " targets"
              : selected.provider.replaceAll("_", " ")}
          </small>
        </div>
      </div>
      {environments.length > 0 && (
        <label className="target-select">
          Environment{" "}
          <Select
            aria-label="Select environment"
            value={globalPage && environment ? environment.id : ""}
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
      )}
      <nav aria-label="Workspace">
        <a href="#/environments/root">
          <LayoutDashboard className="size-4" />
          {rootEnvironment?.label || "Home"}
        </a>
        {(globalPage
          ? environment?.navigation || []
          : rootEnvironment?.navigation || []
        ).map((entry) => {
          if (entry.item === "settings" && !settings) return null;
          const builtins = {
            environments: ["Environments", "#/environments"],
            targets: ["Targets", "#/~targets"],
            checks: ["Checks", "#/~checks"],
            operations: ["Operations", "#/~runs"],
            settings: ["Settings", "#/settings"],
          };
          const scope = globalPage ? environment?.id : "root";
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
                aria-current={location.hash === href ? "page" : undefined}
              >
                <FeatureIcon
                  name={
                    entry.batch
                      ? "terminal"
                      : entry.item === "settings"
                        ? "settings"
                        : {
                            targets: "server",
                            checks: "activity",
                            operations: "checklist",
                          }[entry.item] || "dashboard"
                  }
                />
                {entry.label || title}
              </a>
            </React.Fragment>
          );
        })}
        {[...navigation].map(([group, entries]) => (
          <div className="nav-group" key={group}>
            <div className="nav-label">{group}</div>
            {entries.map((entry) => (
              <a
                key={entry.id}
                href={
                  entry.settings ? "#/settings" : link(selected.id, entry.id)
                }
                aria-current={
                  (
                    entry.settings
                      ? settingsPage
                      : !settingsPage && !globalPage && entry.id === feature?.id
                  )
                    ? "page"
                    : undefined
                }
              >
                <FeatureIcon
                  name={entry.icon || (entry.settings ? "settings" : undefined)}
                />
                {entry.title}
              </a>
            ))}
          </div>
        ))}
      </nav>
    </aside>
  );
}

import React from "react";
import { Card, cn } from "../../components/ui/primitives";

export default function SettingsNavigation({ active, sections }) {
  return (
    <nav
      aria-label="Settings"
      className="mb-6 flex flex-wrap border-b border-border"
    >
      {[
        ["overview", "Overview", "#/settings/~overview"],
        ["users", "Users", "#/settings/~users"],
        ["roles", "Roles", "#/settings/~roles"],
        ["credentials", "Credentials", "#/settings/~credentials"],
        ["mcp", "AI assistant access", "#/settings/~mcp"],
        ["notifications", "Notifications", "#/settings/~notifications"],
        ["environments", "Home & environments", "#/settings/~environments"],
        ["configuration", "Configuration", "#/settings"],
        ["history", "History", "#/settings/~history"],
      ]
        .filter(
          ([id]) =>
            !sections ||
            sections.includes(id) ||
            (id === "overview" && sections.includes("configuration")),
        )
        .map(([id, label, href]) => (
          <a
            key={id}
            href={href}
            aria-current={active === id ? "page" : undefined}
            className={cn(
              "shrink-0 whitespace-nowrap border-b-2 px-4 py-3 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring",
              active === id
                ? "border-primary text-primary"
                : "border-transparent text-muted-foreground hover:border-border hover:text-foreground",
            )}
          >
            {label}
          </a>
        ))}
    </nav>
  );
}

const settingsGroups = [
  [
    "Connections",
    [
      ["Targets", "#/~targets", "See your connected servers and APIs."],
      [
        "Connect a server or API",
        "#/~integrations",
        "Set up Docker, SSH, or an HTTP API.",
      ],
      [
        "Credentials",
        "#/settings/~credentials",
        "Manage reusable connection credentials.",
      ],
    ],
  ],
  [
    "Users & access",
    [
      ["Users", "#/settings/~users", "Manage accounts and assign roles."],
      [
        "Roles",
        "#/settings/~roles",
        "Set target permissions and public dashboard access.",
      ],
      [
        "AI assistant access (MCP)",
        "#/settings/~mcp",
        "Connect an assistant and manage its access tokens.",
      ],
    ],
  ],
  [
    "Notifications & navigation",
    [
      [
        "Notifications",
        "#/settings/~notifications",
        "Set destinations, test delivery, and choose which checks send alerts.",
      ],
      [
        "Home & environments",
        "#/settings/~environments",
        "Group targets and arrange the sidebar and dashboards.",
      ],
    ],
  ],
  [
    "Advanced configuration",
    [
      [
        "Configuration",
        "#/settings",
        "Edit YAML, review changes, and import or export documents.",
      ],
      [
        "Revision history",
        "#/settings/~history",
        "Compare saved revisions and restore a file to a draft.",
      ],
    ],
  ],
];

export function SettingsOverview() {
  return (
    <>
      <div className="page-head">
        <h1>Settings</h1>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        {settingsGroups.map(([title, links]) => (
          <Card key={title} className="space-y-3 p-4">
            <h2>{title}</h2>
            <ul className="divide-y divide-border">
              {links.map(([label, href, description]) => (
                <li key={href} className="py-2">
                  <a className="view-link font-medium" href={href}>
                    {label}
                  </a>
                  <p className="text-sm text-muted-foreground">{description}</p>
                </li>
              ))}
            </ul>
          </Card>
        ))}
      </div>
    </>
  );
}

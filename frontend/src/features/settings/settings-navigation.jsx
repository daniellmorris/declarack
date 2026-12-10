import React from "react";
import { cn } from "../../components/ui/primitives";

export default function SettingsNavigation({ active, sections }) {
  return (
    <nav
      aria-label="Settings"
      className="mb-6 flex overflow-x-auto border-b border-border"
    >
      {[
        ["configuration", "Configuration", "#/settings"],
        ["mcp", "MCP", "#/settings/~mcp"],
        ["history", "History", "#/settings/~history"],
        ["users", "Users", "#/settings/~users"],
        ["roles", "Roles", "#/settings/~roles"],
        ["credentials", "Credentials", "#/settings/~credentials"],
        ["notifications", "Notifications", "#/settings/~notifications"],
        ["environments", "Home & environments", "#/settings/~environments"],
      ]
        .filter(([id]) => !sections || sections.includes(id))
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

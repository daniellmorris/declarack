import React from "react";
import { Alert } from "../../components/ui/primitives";

export default function RoleChoices({
  definitions,
  value,
  onChange,
  disabled,
}) {
  return (
    <fieldset className="space-y-3" disabled={disabled}>
      <legend className="mb-2 font-medium">Account roles</legend>
      <p className="text-sm text-muted-foreground">
        Role definitions come from system configuration and apply on activation.
        {definitions.some((role) => role.protected) && (
          <>
            {" "}
            <a className="view-link" href="#/settings/~roles">
              Manage roles
            </a>
          </>
        )}
      </p>
      {definitions.length === 0 && (
        <Alert>
          No assignable roles. Ask an administrator to configure one.
        </Alert>
      )}
      {definitions.map((role) => (
        <label
          key={role.id}
          className="flex items-start gap-3 rounded-lg border border-border p-3"
        >
          <input
            type="checkbox"
            aria-label={role.label}
            checked={value.includes(role.id)}
            onChange={(event) =>
              onChange(
                event.target.checked
                  ? [...value, role.id]
                  : value.filter((id) => id !== role.id),
              )
            }
          />
          <span>
            <strong>{role.label}</strong>
            <span className="block text-sm text-muted-foreground">
              {role.protected
                ? "Full installation access. Protected recovery role."
                : role.grants
                    .map(
                      (grant) =>
                        `${grant.operations.length} permissions ${grant.targets?.length ? "on " + grant.targets.join(", ") : "for user administration"}`,
                    )
                    .join("; ") || "No permissions granted."}
            </span>
          </span>
        </label>
      ))}
      {value.includes("administrator") && (
        <p className="text-sm text-muted-foreground">
          Selecting Administrator grants full administrator access.
        </p>
      )}
      <details>
        <summary className="cursor-pointer text-sm">
          Effective permission grants
        </summary>
        <ul className="mt-2 space-y-2 text-sm">
          {definitions
            .filter((role) => value.includes(role.id))
            .map((role) => (
              <li key={role.id}>
                {role.protected
                  ? "All installation and target operations"
                  : role.grants.map((grant, index) => (
                      <div key={index}>
                        {grant.targets?.join(", ") || "Installation"}:{" "}
                        {grant.operations.join(", ")}
                      </div>
                    ))}
              </li>
            ))}
        </ul>
      </details>
    </fieldset>
  );
}

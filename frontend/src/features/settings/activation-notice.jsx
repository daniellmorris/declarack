import React from "react";
import { Alert, Button } from "../../components/ui/primitives";

export default function ActivationNotice({
  message,
  revision,
  disabled,
  onActivate,
  children,
  label = "Activate saved changes",
}) {
  if (!message && !revision && !children) return null;
  return (
    <Alert className="space-y-2">
      <p role="status">
        {message || "Saved changes are waiting for activation."}
      </p>
      {children}
      {revision && (
        <div className="flex flex-wrap items-center gap-2">
          <Button disabled={disabled} onClick={() => onActivate(revision)}>
            {label}
          </Button>
          <span className="text-sm text-muted-foreground">
            Applies all saved changes in revision{" "}
            <code>{revision.slice(0, 12)}</code>.
          </span>
        </div>
      )}
    </Alert>
  );
}

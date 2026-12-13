import React from "react";
import ActivationPreview from "./activation-preview";
import { Alert, Button } from "../../components/ui/primitives";

export default function ActivationNotice({
  api,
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
      {api && revision && label === "Activate saved changes" && (
        <ActivationPreview key={revision} api={api} revision={revision} />
      )}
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

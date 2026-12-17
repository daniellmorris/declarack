import React, { useEffect, useState } from "react";
import ActionLabel from "./action-label";
import { Button } from "./primitives";
import { evaluate } from "../../lib/view-values.mjs";

export default function ConfiguredActionButton({
  action,
  entry,
  disabled,
  onClick,
}) {
  const [eligibility, setEligibility] = useState(null);
  useEffect(() => {
    let active = true;
    if (entry && (action.enabled_when || action.visible_when))
      Promise.all([
        action.enabled_when ? evaluate(action.enabled_when, entry) : true,
        action.visible_when ? evaluate(action.visible_when, entry) : true,
      ])
        .then(([enabled, visible]) => {
          if (active)
            setEligibility({
              action,
              entry,
              enabled: Boolean(enabled),
              visible: Boolean(visible),
            });
        })
        .catch(() => {
          if (active)
            setEligibility({ action, entry, enabled: false, visible: false });
        });
    return () => {
      active = false;
    };
  }, [action, entry]);
  const current =
    eligibility?.action === action && eligibility?.entry === entry;
  const enabled = !action.enabled_when || (current && eligibility.enabled);
  if (action.visible_when && entry && !(current && eligibility.visible))
    return null;
  return (
    <Button
      disabled={disabled || !enabled}
      title={action.help || action.confirmation || action.label}
      variant={action.variant}
      onClick={onClick}
    >
      <ActionLabel action={action} />
    </Button>
  );
}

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
    if (action.enabled_when && entry)
      evaluate(action.enabled_when, entry)
        .then((value) => {
          if (active)
            setEligibility({ action, entry, enabled: Boolean(value) });
        })
        .catch(() => {
          if (active) setEligibility({ action, entry, enabled: false });
        });
    return () => {
      active = false;
    };
  }, [action, entry]);
  const enabled =
    !action.enabled_when ||
    (eligibility?.action === action &&
      eligibility?.entry === entry &&
      eligibility.enabled);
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

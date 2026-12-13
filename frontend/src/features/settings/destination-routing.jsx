import React from "react";
import { Button, Select } from "../../components/ui/primitives";

export default function DestinationRouting({
  catalog,
  destination,
  selected,
  disabled,
  onDestination,
  onSelection,
  onReview,
}) {
  const editable = catalog.editable && !disabled;
  const available = catalog.checks.filter(
    (check) => !check.notify.includes(destination),
  );
  return (
    <div className="space-y-4">
      <label className="grid max-w-md gap-2">
        Notification destination
        <Select
          aria-label="Notification destination"
          value={destination}
          disabled={!editable}
          onChange={(event) => onDestination(event.target.value)}
        >
          <option value="">Choose a destination…</option>
          {catalog.notifications.map(({ id, profile }) => (
            <option key={id} value={id}>
              {profile.label || id}
            </option>
          ))}
        </Select>
      </label>
      {!catalog.notifications.length && (
        <p>Create a destination before routing checks.</p>
      )}
      {!catalog.checks.length && (
        <p>
          No checks configured.{" "}
          <a className="view-link" href="#/~checks/~new">
            Create a check
          </a>
        </p>
      )}
      {destination && catalog.checks.length > 0 && (
        <>
          <fieldset className="space-y-2">
            <legend className="mb-2 font-medium">
              Checks that send to this destination
            </legend>
            {catalog.checks.map((check) => {
              const routed = check.notify.includes(destination);
              return (
                <label key={check.id} className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={routed || selected.includes(check.id)}
                    disabled={!editable || routed}
                    onChange={(event) =>
                      onSelection(
                        event.target.checked
                          ? [...selected, check.id]
                          : selected.filter((id) => id !== check.id),
                      )
                    }
                  />
                  <span>{check.title}</span>
                  {routed && (
                    <small className="text-muted-foreground">
                      Already routed
                    </small>
                  )}
                </label>
              );
            })}
          </fieldset>
          <p className="text-sm text-muted-foreground">
            {selected.length} selected to add. Existing destinations stay
            assigned.
          </p>
          <div className="row-actions">
            <Button disabled={!editable || !selected.length} onClick={onReview}>
              Review routing for selected checks
            </Button>
            <Button
              variant="outline"
              disabled={
                !editable ||
                !available.length ||
                selected.length === available.length
              }
              onClick={() => onSelection(available.map(({ id }) => id))}
            >
              Select all unrouted checks
            </Button>
            {selected.length > 0 && (
              <Button
                variant="outline"
                disabled={!editable}
                onClick={() => onSelection([])}
              >
                Clear selection
              </Button>
            )}
          </div>
        </>
      )}
    </div>
  );
}

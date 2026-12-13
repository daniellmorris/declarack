import React, { useState } from "react";
import { Alert, Button, Input, Select } from "../../components/ui/primitives";

export function NoChecks({ catalog }) {
  return (
    <p>
      No checks configured.{" "}
      {catalog.editable &&
        (catalog.has_targets ? (
          <a className="view-link" href="#/~checks/~new">
            Create a check
          </a>
        ) : (
          <a className="view-link" href="#/~integrations">
            Connect a server or API
          </a>
        ))}
    </p>
  );
}

export function NoDestinations({ editable }) {
  return (
    <p>
      Create a destination before routing checks.{" "}
      {editable && (
        <a className="view-link" href="#/settings/~notifications/~new">
          Set up destination
        </a>
      )}
    </p>
  );
}

export function CheckIdentity({ check }) {
  return (
    <span className="min-w-0 break-words">
      <span className="block">{check.title}</span>
      <small className="block text-muted-foreground">
        {check.target} · {check.id}
      </small>
    </span>
  );
}

export default function DestinationRouting({
  catalog,
  destination,
  selected,
  draftCount,
  disabled,
  onDestination,
  onSelection,
  onDiscard,
  onReview,
}) {
  const [search, setSearch] = useState("");
  const editable = catalog.editable && !disabled;
  const query = search.trim().toLowerCase();
  const hasOtherDrafts = draftCount > (selected.length ? 1 : 0);
  const visible = catalog.checks.filter((check) =>
    [check.title, check.id, check.target].some((value) =>
      value?.toLowerCase().includes(query),
    ),
  );
  const available = visible
    .filter((check) => !check.notify.includes(destination))
    .map((check) => check.id);
  return (
    <div className="space-y-4">
      {!catalog.editable && (
        <Alert>
          Routing is read only. Choose a destination to inspect its checks.
        </Alert>
      )}
      {catalog.notifications.length ? (
        <label className="grid max-w-md gap-2">
          Notification destination
          <Select
            aria-label="Notification destination"
            value={destination}
            disabled={disabled}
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
      ) : (
        <NoDestinations editable={catalog.editable} />
      )}
      {!catalog.checks.length && <NoChecks catalog={catalog} />}
      {destination && catalog.checks.length > 0 && (
        <>
          <label className="grid max-w-md gap-2">
            Filter checks
            <Input
              type="search"
              value={search}
              placeholder="Name, target, or check ID"
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          {catalog.editable && (
            <div className="sticky top-0 z-10 space-y-2 rounded-md bg-surface py-2">
              <p className="text-sm text-muted-foreground" role="status">
                {selected.length} selected for this destination.
                {hasOtherDrafts &&
                  " Selections for other destinations are kept."}
              </p>
              <div className="row-actions">
                <Button
                  disabled={!editable || !selected.length}
                  onClick={onReview}
                >
                  Review routing for selected checks
                </Button>
                <Button
                  variant="outline"
                  disabled={
                    !editable || available.every((id) => selected.includes(id))
                  }
                  onClick={() =>
                    onSelection([...new Set([...selected, ...available])])
                  }
                >
                  {query
                    ? "Select matching unrouted checks"
                    : "Select all unrouted checks"}
                </Button>
                {!!selected.length && (
                  <Button
                    variant="outline"
                    disabled={!editable}
                    onClick={() => onSelection([])}
                  >
                    Clear selection
                  </Button>
                )}
                {hasOtherDrafts && (
                  <Button
                    variant="outline"
                    disabled={!editable}
                    onClick={onDiscard}
                  >
                    Discard all routing selections
                  </Button>
                )}
              </div>
            </div>
          )}
          <fieldset className="space-y-2">
            <legend className="mb-2 font-medium">
              Checks for this destination
            </legend>
            {!visible.length && <p>No checks match your filter.</p>}
            {visible.map((check) => {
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
                  <CheckIdentity check={check} />
                  {routed && (
                    <small className="text-muted-foreground">
                      Already routed
                    </small>
                  )}
                </label>
              );
            })}
          </fieldset>
        </>
      )}
      {!destination && hasOtherDrafts && (
        <Button variant="outline" disabled={!editable} onClick={onDiscard}>
          Discard all routing selections
        </Button>
      )}
    </div>
  );
}

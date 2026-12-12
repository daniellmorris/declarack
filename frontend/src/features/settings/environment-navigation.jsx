import React from "react";
import { Button, Input, Select } from "../../components/ui/primitives";
const tools = ["environments", "targets", "checks", "operations", "settings"];

export default function EnvironmentNavigation({
  id,
  value,
  catalog,
  busy,
  change,
}) {
  function updateEntry(index, patch) {
    change({
      ...value,
      navigation: value.navigation.map((entry, position) =>
        position === index ? { ...entry, ...patch } : entry,
      ),
    });
  }
  function move(index, offset) {
    const navigation = [...value.navigation];
    [navigation[index], navigation[index + offset]] = [
      navigation[index + offset],
      navigation[index],
    ];
    change({ ...value, navigation });
  }
  const available = [
    ...(id === "root" ? tools.map((item) => ({ item })) : []),
    ...value.pages.map((page) => ({ page })),
    ...value.batches.map((batch) => ({ batch })),
  ].filter(
    (entry) =>
      !value.navigation.some((existing) =>
        Object.keys(entry).every((key) => entry[key] === existing[key]),
      ),
  );
  function title(entry) {
    if (entry.item) return entry.item[0].toUpperCase() + entry.item.slice(1);
    const kind = entry.page ? "pages" : "batches";
    const identifier = entry.page || entry.batch;
    return (
      catalog?.[kind].find((item) => item.id === identifier)?.label ||
      identifier
    );
  }
  return (
    <>
      <h2>Navigation</h2>
      <p className="text-sm text-muted-foreground">
        Order links with the arrows. A group starts a heading before that link.
        Removing a link hides it from navigation; it does not change
        permissions.
      </p>
      <details className="rounded-md border border-border p-3" open>
        <summary className="cursor-pointer font-medium">
          Sidebar preview
        </summary>
        <ul className="mt-2 space-y-1 text-sm">
          {value.navigation.map((entry, index) => (
            <li key={index}>
              {entry.group && (
                <p className="mt-2 font-semibold text-muted-foreground">
                  {entry.group}
                </p>
              )}
              <span className="block px-2 py-1">
                {entry.label || title(entry)}
              </span>
            </li>
          ))}
          {!value.navigation.length && <li>No sidebar links selected.</li>}
        </ul>
      </details>
      {value.navigation.map((entry, index) => (
        <div
          key={index}
          className="grid gap-2 rounded-md border border-border p-3 sm:grid-cols-3"
        >
          <strong>{title(entry)}</strong>
          <Input
            aria-label={`Link ${index + 1} label`}
            placeholder="Custom label (optional)"
            value={entry.label || ""}
            disabled={busy}
            onChange={(event) =>
              updateEntry(index, {
                label: event.target.value || undefined,
              })
            }
          />
          <Input
            aria-label={`Link ${index + 1} group`}
            placeholder="Group heading (optional)"
            value={entry.group || ""}
            disabled={busy}
            onChange={(event) =>
              updateEntry(index, {
                group: event.target.value || undefined,
              })
            }
          />
          <div className="flex gap-2">
            <Button
              variant="outline"
              aria-label={`Move ${title(entry)} up`}
              disabled={busy || index === 0}
              onClick={() => move(index, -1)}
            >
              ↑
            </Button>
            <Button
              variant="outline"
              aria-label={`Move ${title(entry)} down`}
              disabled={busy || index === value.navigation.length - 1}
              onClick={() => move(index, 1)}
            >
              ↓
            </Button>
            <Button
              variant="outline"
              disabled={busy}
              onClick={() =>
                change({
                  ...value,
                  navigation: value.navigation.filter(
                    (_, position) => position !== index,
                  ),
                })
              }
            >
              Remove link
            </Button>
          </div>
        </div>
      ))}
      <Select
        aria-label="Add navigation link"
        value=""
        disabled={busy || !available.length}
        onChange={(event) =>
          change({
            ...value,
            navigation: [...value.navigation, JSON.parse(event.target.value)],
          })
        }
      >
        <option value="" disabled>
          Add navigation link…
        </option>
        {available.map((entry) => (
          <option key={JSON.stringify(entry)} value={JSON.stringify(entry)}>
            {title(entry)}
          </option>
        ))}
      </Select>
    </>
  );
}

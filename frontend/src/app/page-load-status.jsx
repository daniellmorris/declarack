import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useState,
} from "react";
import { Info, LoaderCircle } from "lucide-react";
import { summarizeLoads } from "../lib/load-status.mjs";

const LoadRecords = createContext([]);
const ReportLoads = createContext(null);

export function PageLoadStatusProvider({ children }) {
  const [groups, setGroups] = useState({});
  const report = useCallback(
    (id, records) =>
      setGroups((previous) => {
        const next = { ...previous };
        if (records === null) delete next[id];
        else next[id] = records;
        return next;
      }),
    [],
  );
  const records = useMemo(() => Object.values(groups).flat(), [groups]);
  return (
    <ReportLoads.Provider value={report}>
      <LoadRecords.Provider value={records}>{children}</LoadRecords.Provider>
    </ReportLoads.Provider>
  );
}

export function useReportLoads(records) {
  const report = useContext(ReportLoads),
    id = useId();
  const serialized = JSON.stringify(records);
  useEffect(() => {
    report?.(id, JSON.parse(serialized));
  }, [report, id, serialized]);
  useEffect(() => () => report?.(id, null), [report, id]);
}

export function LoadStatus({ records }) {
  const summary = summarizeLoads(records);
  const [hover, setHover] = useState(false),
    [focus, setFocus] = useState(false),
    [pinned, setPinned] = useState(false);
  const id = useId(),
    open = hover || focus || pinned;
  if (summary.empty) return null;
  const errors = summary.failedTargets
    ? `${summary.failedTargets} ${summary.failedTargets === 1 ? "target" : "targets"} with load errors`
    : "";
  const progress = summary.pending
    ? summary.lastChecked
      ? "Updating…"
      : "Loading…"
    : summary.idle
      ? "On demand"
      : summary.lastChecked
        ? `Updated ${new Date(summary.lastChecked).toLocaleTimeString()}`
        : "Updated";
  return (
    <div className="flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
      {summary.pending && (
        <LoaderCircle
          className="size-3.5 shrink-0 animate-spin motion-reduce:animate-none"
          aria-hidden="true"
        />
      )}
      <span role="status" aria-live="polite" aria-atomic="true">
        {summary.pending || !errors ? progress : errors}
        {summary.pending && errors ? ` · ${errors}` : ""}
      </span>
      {summary.failures.length > 0 && (
        <div
          className="relative shrink-0"
          onMouseEnter={() => setHover(true)}
          onMouseLeave={() => setHover(false)}
        >
          <button
            type="button"
            className="grid size-7 place-items-center rounded-md text-destructive hover:bg-elevated focus-visible:outline-2 focus-visible:outline-ring"
            aria-label="View targets with load errors"
            aria-expanded={open}
            aria-describedby={open ? id : undefined}
            onFocus={() => setFocus(true)}
            onBlur={() => {
              setFocus(false);
              setPinned(false);
            }}
            onClick={() => setPinned(true)}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                setHover(false);
                setFocus(false);
                setPinned(false);
              }
            }}
          >
            <Info className="size-4" aria-hidden="true" />
          </button>
          {open && (
            <div
              id={id}
              role="tooltip"
              className="absolute top-full right-0 z-50 mt-1 w-[min(26rem,calc(100vw-2rem))] max-sm:fixed max-sm:inset-x-4 max-sm:top-16 max-sm:w-auto rounded-lg border border-border bg-surface p-3 text-left text-xs text-foreground shadow-xl"
            >
              <strong>Targets with load errors</strong>
              <ul className="mt-2 grid gap-2">
                {summary.failures.map((record, index) => (
                  <li key={index} className="break-words">
                    <span className="font-medium">
                      {record.label || record.target}
                    </span>
                    {record.source && (
                      <span className="text-muted-foreground">
                        {" "}
                        · {record.source}
                      </span>
                    )}
                    <p className="mt-0.5 text-muted-foreground">
                      {record.error || "Source unavailable"}
                    </p>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-muted-foreground">
                Other loaded data remains available. Refresh to retry.
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function PageLoadStatus() {
  return <LoadStatus records={useContext(LoadRecords)} />;
}

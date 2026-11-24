// Collection outcomes are not workload-health checks. Deduplicate failures by target.
export function summarizeLoads(records) {
  const failures = records.filter((record) => record.state === "error");
  const failedTargets = new Set(failures.map((record) => record.target));
  const pending = records.some(
    (record) => record.state === "loading" || record.refreshing,
  );
  const checked = records
    .filter((record) => record.checked != null)
    .map((record) => new Date(record.checked).getTime())
    .filter(Number.isFinite);
  const lastChecked = checked.length ? Math.max(...checked) : null;
  return {
    failures,
    failedTargets: failedTargets.size,
    pending,
    lastChecked,
    idle:
      records.length > 0 && records.every((record) => record.state === "idle"),
    empty: !records.length,
  };
}

// Publish metadata only; source results can be large and stay with their renderer.
export function loadRecord(descriptor, result) {
  const { state, checked, error, refreshing } = result;
  return { ...descriptor, state, checked, error, refreshing };
}

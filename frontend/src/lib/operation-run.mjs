export async function awaitOperationRun(
  id,
  {
    api,
    onUpdate,
    signal,
    delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  },
) {
  let failures = 0;
  while (!signal?.aborted) {
    let run;
    try {
      run = await api("v1/runs/" + encodeURIComponent(id), "GET", undefined, {
        signal,
      });
      failures = 0;
    } catch (error) {
      if (signal?.aborted) break;
      if (++failures >= 3) {
        error.details = { ...error.details, run_id: id };
        throw error;
      }
      await delay(750);
      continue;
    }
    onUpdate?.(run);
    if (run.status === "completed") return { ...run.result, run_id: id };
    if (["failed", "interrupted"].includes(run.status)) {
      const error = new Error(run.error || "Operation did not complete.");
      error.details = { run_id: id };
      throw error;
    }
    await delay(750);
  }
  const error = new Error(
    "Stopped watching; the server operation may still be running.",
  );
  error.details = { run_id: id };
  throw error;
}

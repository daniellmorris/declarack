import { mapSummaryPanels } from "./summary-panels.mjs";
// Share a bounded request queue across all environment cards.
export function createLimiter(limit = 4) {
  let active = 0;
  const queue = [];
  function next() {
    while (active < limit && queue.length) {
      active++;
      const { work, resolve, reject } = queue.shift();
      Promise.resolve()
        .then(work)
        .then(resolve, reject)
        .finally(() => {
          active--;
          next();
        });
    }
  }
  return (work) =>
    new Promise((resolve, reject) => {
      queue.push({ work, resolve, reject });
      next();
    });
}

export async function collectEnvironment(
  target,
  { api, evaluate, limit, signal, update },
) {
  const features = summaryFeatures(target);
  await Promise.all(
    features.map(async (feature) => {
      try {
        const summary = await limit(async () => {
          signal.throwIfAborted();
          const response = await api(
            "v1/targets/" +
              encodeURIComponent(target.id) +
              "/operations/" +
              encodeURIComponent(feature.operation) +
              "/run",
            "POST",
            {},
            { signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]) },
          );
          signal.throwIfAborted();
          const cards = await Promise.all(
            feature.environment.cards.map(async (card) => ({
              ...card,
              value: await evaluate(card.value, response.result),
              caption: card.caption
                ? await evaluate(card.caption, response.result)
                : undefined,
              tone: card.tone
                ? await evaluate(card.tone, response.result)
                : undefined,
            })),
          );
          const panels = await mapSummaryPanels(
            feature.panels || [],
            response.result,
            evaluate,
            5,
          );
          return { cards, panels };
        });
        if (!signal.aborted)
          update(feature.id, {
            ...summary,
            checked: new Date(),
            state: "ready",
          });
      } catch (error) {
        if (!signal.aborted)
          update(feature.id, {
            state: "error",
            error:
              error.name === "TimeoutError"
                ? "Request timed out after 15 seconds."
                : error.message,
            checked: new Date(),
          });
      }
    }),
  );
}

export function environmentStatus(sections) {
  const values = Object.values(sections);
  if (!values.length) return "No summary";
  if (values.some((value) => value.state === "loading")) return "Checking";
  if (values.every((value) => value.state === "error")) return "Unavailable";
  if (values.some((value) => value.state === "error")) return "Partial";
  return "Loaded";
}

export function summaryFeatures(target) {
  return target.features.filter(
    (feature) =>
      feature.environment &&
      !feature.manual &&
      !Object.keys(feature.inputs || {}).length,
  );
}

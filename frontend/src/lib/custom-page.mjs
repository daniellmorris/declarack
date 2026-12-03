import { resolveTone } from "./presentation-tones.mjs";
export async function collectPageSources(
  definitions,
  { api, signal, limit, update, selected },
) {
  await Promise.all(
    Object.entries(definitions)
      .filter(([name, source]) =>
        selected ? name === selected : !source.manual,
      )
      .map(async ([name, source]) => {
        if (!signal.aborted) update(name, { state: "loading" });
        try {
          const result = await limit(async () => {
            signal.throwIfAborted();
            const response = await api(
              "v1/targets/" +
                encodeURIComponent(source.target) +
                "/operations/" +
                encodeURIComponent(source.operation) +
                "/run",
              "POST",
              source.inputs || {},
              { signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]) },
            );
            signal.throwIfAborted();
            return response.result;
          });
          if (!signal.aborted)
            update(name, {
              state: "ready",
              result,
              checked: new Date().toISOString(),
            });
        } catch (error) {
          if (!signal.aborted)
            update(name, {
              state: "error",
              error:
                error.name === "TimeoutError"
                  ? "Request timed out after 15 seconds."
                  : error.message,
              checked: new Date().toISOString(),
            });
        }
      }),
  );
}

export function pageContext(sources) {
  return {
    sources,
    data: Object.fromEntries(
      Object.entries(sources)
        .filter(([, source]) => source.state === "ready")
        .map(([name, source]) => [name, source.result]),
    ),
  };
}

export function dependencyState(names, sources) {
  if (names.some((name) => sources[name]?.state === "error")) return "error";
  if (names.some((name) => sources[name]?.state === "idle" || !sources[name]))
    return "idle";
  if (names.some((name) => sources[name]?.state === "loading"))
    return "loading";
  return "ready";
}

export async function mapPageMetric(card, context, evaluate) {
  const state = dependencyState(card.sources, context.sources);
  if (state !== "ready") return { state };
  try {
    return {
      state,
      value: await evaluate(card.value, context),
      caption: card.caption ? await evaluate(card.caption, context) : undefined,
      tone: await resolveTone(card.tone, context, evaluate),
    };
  } catch (error) {
    return { state: "error", error: error.message };
  }
}

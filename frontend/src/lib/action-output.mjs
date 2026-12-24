import { rowKey } from "./table-tools.mjs";

export function outputRowKey(feature, entry) {
  return rowKey(
    { entry },
    feature.selection_key ||
      feature.details?.row_id ||
      feature.children?.row_id,
  );
}

export function outputPresentation(action) {
  return {
    placement: action.presentation?.placement || "page",
    viewer:
      action.presentation?.viewer ||
      (action.output === "logs"
        ? "logs"
        : action.output === "json"
          ? "json"
          : "text"),
  };
}

export function outputValue(action, response) {
  return ["json", "$"].includes(action.output)
    ? response
    : response?.[action.output];
}

// One result per row (and one page result). Closing/replacing invalidates late replies.
export function actionOutputReducer(state, event) {
  if (event.type === "clear") return {};
  if (event.type === "close") {
    const next = { ...state };
    delete next[event.slot];
    return next;
  }
  if (event.type === "start") return { ...state, [event.slot]: event.result };
  if (state[event.slot]?.request !== event.request) return state;
  return { ...state, [event.slot]: { ...state[event.slot], ...event.result } };
}

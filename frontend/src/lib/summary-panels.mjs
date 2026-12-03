import { resolveTone } from "./presentation-tones.mjs";
import { array } from "./view-values.mjs";

export function mapSummaryPanels(definitions, raw, evaluate, limit = Infinity) {
  return Promise.all(
    definitions.map(async (panel) => {
      const rows = array(await evaluate(panel.rows, raw));
      return {
        ...panel,
        total: rows.length,
        items: await Promise.all(
          rows.slice(0, limit).map(async (entry) => ({
            id: entry[panel.row_id],
            rowTone: await resolveTone(panel.row_tone, entry, evaluate),
            cells: await Promise.all(
              panel.columns.map((column) => evaluate(column.value, entry)),
            ),
            tones: await Promise.all(
              panel.columns.map((column) =>
                resolveTone(column.tone, entry, evaluate),
              ),
            ),
          })),
        ),
      };
    }),
  );
}

import { resolveTone } from "./presentation-tones.mjs";
import { array } from "./view-values.mjs";

export async function mapTableRows(definition, data, evaluate) {
  const entries = array(await evaluate(definition.rows || "$", data));
  return Promise.all(
    entries.map(async (entry) => {
      const columns = definition.columns || [];
      const cells = await Promise.all(
        columns.map((column) => evaluate(column.value, entry)),
      );
      return {
        entry,
        cells,
        rowTone: await resolveTone(definition.row_tone, entry, evaluate),
        filters: Object.fromEntries(
          await Promise.all(
            (definition.filters || []).map(async (filter) => [
              filter.key,
              await evaluate(filter.value, entry),
            ]),
          ),
        ),
        sortValues: await Promise.all(
          columns.map((column, index) =>
            column.sort_value
              ? evaluate(column.sort_value, entry)
              : cells[index],
          ),
        ),
        tones: await Promise.all(
          columns.map((column) => resolveTone(column.tone, entry, evaluate)),
        ),
        linkEnabled: await Promise.all(
          columns.map((column) =>
            column.link_when ? evaluate(column.link_when, entry) : true,
          ),
        ),
        visible: await Promise.all(
          (definition.actions || []).map(async (action) =>
            action.visible_when
              ? Boolean(await evaluate(action.visible_when, entry))
              : true,
          ),
        ),
        enabled: await Promise.all(
          (definition.actions || []).map(async (action) =>
            action.enabled_when
              ? Boolean(await evaluate(action.enabled_when, entry))
              : true,
          ),
        ),
      };
    }),
  );
}

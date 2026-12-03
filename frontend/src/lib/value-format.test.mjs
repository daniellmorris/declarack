import test from "node:test";
import assert from "node:assert/strict";
import { formatValue, exactValue } from "./value-format.mjs";
import { resolveTone, toneName } from "./presentation-tones.mjs";
import { mapTableRows } from "./table-rows.mjs";
import { csvText, exportText } from "./table-tools.mjs";
import { evaluate } from "./view-values.mjs";

test("formats preserve unknown, zero, negative and exact source values", () => {
  assert.equal(formatValue(null, "bytes"), "—");
  assert.equal(formatValue(0, "bytes"), "0 B");
  assert.equal(formatValue(-1024, "bytes"), "-1 KiB");
  assert.equal(formatValue(106021498880, "bytes"), "98.7 GiB");
  assert.equal(formatValue(90061, "duration"), "1d 1h");
  assert.equal(formatValue(0.025, "duration"), "25 ms");
  assert.equal(formatValue(1532, "latency"), "1.5 s");
  assert.equal(formatValue(73.174, "percent"), "73.2%");
  assert.equal(
    formatValue(1254300, { type: "compact", precision: 2 }),
    "1.25M",
  );
  assert.equal(formatValue("1024", "bytes"), "1024");
  assert.equal(formatValue(Infinity, "compact"), "—");
  assert.equal(exactValue(106021498880, "bytes"), "106021498880 bytes");
});

test("presentation mapping leaves sorting and exports numeric and precise", async () => {
  const columns = [
    { label: "Size", value: "size", format: "bytes", tone: "info", index: 0 },
  ];
  const rows = await mapTableRows(
    { columns, row_tone: 'size > 1000 ? "warning" : "default"' },
    [{ size: 2049 }, { size: 0 }],
    evaluate,
  );
  assert.equal(rows[0].rowTone, "warning");
  assert.equal(rows[0].sortValues[0], 2049);
  assert.equal(rows[0].cells[0], 2049);
  assert.match(csvText(columns, rows), /2049/);
  assert.equal(JSON.parse(exportText("json", columns, rows))[0].size, 2049);
  assert.equal(rows[0].tones[0], "info");
});

test("only allowlisted tones reach presentation and expressions remain supported", async () => {
  assert.equal(toneName("active"), "success");
  assert.equal(toneName("default"), undefined);
  assert.equal(toneName("bg-red-500 malicious"), undefined);
  assert.equal(await resolveTone("success", {}, evaluate), "success");
  assert.equal(
    await resolveTone(
      'healthy ? "success" : "warning"',
      { healthy: false },
      evaluate,
    ),
    "warning",
  );
});

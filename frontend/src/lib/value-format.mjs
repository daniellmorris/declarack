import { display } from "./view-values.mjs";
const units = {
  bytes: "bytes",
  duration: "seconds",
  latency: "milliseconds",
  percent: "percent",
};
export function formatValue(value, format) {
  if (value === null || value === undefined || value === "") return "—";
  if (!format || typeof value !== "number") return display(value);
  if (!Number.isFinite(value)) return "—";
  const options = typeof format === "string" ? { type: format } : format;
  const precision =
    Number.isInteger(options.precision) &&
    options.precision >= 0 &&
    options.precision <= 6
      ? options.precision
      : 1;
  const number = (n) =>
    new Intl.NumberFormat(undefined, {
      maximumFractionDigits: precision,
    }).format(n);
  switch (options.type) {
    case "number":
      return number(value);
    case "compact":
      return new Intl.NumberFormat(undefined, {
        notation: "compact",
        maximumFractionDigits: precision,
      }).format(value);
    case "percent":
      return number(value) + "%";
    case "bytes": {
      const labels = ["B", "KiB", "MiB", "GiB", "TiB", "PiB", "EiB"];
      const index =
        value === 0
          ? 0
          : Math.max(
              0,
              Math.min(
                labels.length - 1,
                Math.floor(Math.log(Math.abs(value)) / Math.log(1024)),
              ),
            );
      return number(value / 1024 ** index) + " " + labels[index];
    }
    case "latency":
      return Math.abs(value) < 1000
        ? number(value) + " ms"
        : number(value / 1000) + " s";
    case "duration": {
      const sign = value < 0 ? "−" : "";
      let seconds = Math.abs(value);
      if (seconds < 1 && seconds !== 0)
        return sign + number(seconds * 1000) + " ms";
      const parts = [];
      for (const [size, label] of [
        [86400, "d"],
        [3600, "h"],
        [60, "m"],
      ]) {
        const count = Math.floor(seconds / size);
        if (count) {
          parts.push(count + label);
          seconds -= count * size;
        }
        if (parts.length === 2) break;
      }
      if (parts.length < 2 && (seconds || !parts.length))
        parts.push(number(seconds) + "s");
      return sign + parts.join(" ");
    }
    default:
      return display(value);
  }
}
export function exactValue(value, format) {
  const type = typeof format === "string" ? format : format?.type;
  return (
    display(value) +
    (typeof value === "number" && Number.isFinite(value) && units[type]
      ? " " + units[type]
      : "")
  );
}

export function validFormat(value) {
  const options = typeof value === "string" ? { type: value } : value;
  return Boolean(
    options &&
      typeof options === "object" &&
      !Array.isArray(options) &&
      Object.keys(options).every((key) =>
        ["type", "precision"].includes(key),
      ) &&
      ["number", "compact", "bytes", "duration", "percent", "latency"].includes(
        options.type,
      ) &&
      (options.precision === undefined ||
        (Number.isInteger(options.precision) &&
          options.precision >= 0 &&
          options.precision <= 6)),
  );
}

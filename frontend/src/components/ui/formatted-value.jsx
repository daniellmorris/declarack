import React from "react";
import { formatValue, exactValue } from "../../lib/value-format.mjs";

export default function FormattedValue({ value, format }) {
  const exact = format ? exactValue(value, format) : undefined;
  return (
    <span title={exact} aria-label={exact}>
      {formatValue(value, format)}
    </span>
  );
}

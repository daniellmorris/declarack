import React from "react";
import FormattedValue from "./formatted-value";
import { Badge } from "./primitives";

import { display } from "../../lib/view-values.mjs";

export default function DisplayCell({ column, value, overrideTone }) {
  const tone =
    overrideTone ||
    (typeof value === "string" ? column?.badges?.[value] : undefined);
  const content = tone ? (
    <Badge variant={tone} className="capitalize">
      <FormattedValue value={value} format={column?.format} />
    </Badge>
  ) : (
    <FormattedValue value={value} format={column?.format} />
  );
  return column?.truncate ? (
    <span className="block max-w-64 truncate" title={display(value)}>
      {content}
    </span>
  ) : (
    content
  );
}

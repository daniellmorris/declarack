import React, { useEffect, useState } from "react";
import { Alert, Badge } from "../../components/ui/primitives";

import { array, display } from "../../lib/view-values.mjs";

export default function CollectionStatus({ definition, data, evaluate }) {
  const [items, setItems] = useState([]);
  useEffect(() => {
    let active = true;
    Promise.resolve()
      .then(async () => {
        const rows = array(await evaluate(definition.rows, data));
        return Promise.all(
          rows.map(async (row) => ({
            label: display(await evaluate(definition.label, row)),
            error: await evaluate(definition.error, row),
          })),
        );
      })
      .then((value) => {
        if (active) setItems(value);
      })
      .catch(() => {
        if (active) setItems([]);
      });
    return () => {
      active = false;
    };
  }, [definition, data]);
  if (!items.length) return null;
  return (
    <Alert>
      <Badge variant={items.every((item) => !item.error) ? "active" : "muted"}>
        {items.filter((item) => !item.error).length} of {items.length}{" "}
        {definition.title || "resources"} reported
      </Badge>
      {items
        .filter((item) => item.error)
        .map((item, index) => (
          <p key={index}>
            {item.label} · {String(item.error)}
          </p>
        ))}
    </Alert>
  );
}

import React from "react";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { TableHead } from "./primitives";
export default function SortableHeader({ label, index, sort, onSort }) {
  const active = sort.column === index;
  return (
    <TableHead
      scope="col"
      aria-sort={
        active
          ? sort.direction === "asc"
            ? "ascending"
            : "descending"
          : "none"
      }
    >
      <button
        type="button"
        className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-sm text-left hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
        aria-label={"Sort by " + label}
        title={
          "Sort " +
          (active && sort.direction === "asc" ? "descending" : "ascending")
        }
        onClick={() =>
          onSort({
            column: index,
            direction: active && sort.direction === "asc" ? "desc" : "asc",
          })
        }
      >
        {label}
        {active ? (
          sort.direction === "asc" ? (
            <ArrowUp className="size-3" aria-hidden="true" />
          ) : (
            <ArrowDown className="size-3" aria-hidden="true" />
          )
        ) : (
          <ArrowUpDown className="size-3 opacity-40" aria-hidden="true" />
        )}
      </button>
    </TableHead>
  );
}

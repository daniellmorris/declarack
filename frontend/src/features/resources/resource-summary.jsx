import { toneName } from "../../lib/presentation-tones.mjs";
import FormattedValue from "../../components/ui/formatted-value";
import React from "react";

import { ArrowUpRight } from "lucide-react";
import {
  Alert,
  Card,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/primitives";
import { useWorkspaceLink } from "../../app/workspace-navigation";
import FeatureIcon from "../../components/ui/feature-icon";
import DisplayCell from "../../components/ui/display-cell";

export default function ResourceSummary({
  feature,
  error,
  cards,
  target,
  panels,
}) {
  const link = useWorkspaceLink();
  return (
    <>
      <div className="page-head">
        <h1>{feature.title}</h1>
      </div>
      {error && (
        <Alert variant="destructive" role="alert">
          {error}
        </Alert>
      )}
      <div className="snapshot-grid">
        {cards.map((card) => (
          <Card asChild key={card.label}>
            <a
              className="group grid gap-4 p-5 transition-colors hover:border-primary/45"
              href={link(target.id, card.feature)}
            >
              <div className="flex items-center justify-between">
                <span
                  className={
                    "brand-mark " +
                    ({
                      blue: "text-[#a6bbff] bg-[#1f2c4c] border-[#344c7d]",
                      amber: "text-[#f3c499] bg-[#352920] border-[#5a4431]",
                      purple: "text-[#c5afff] bg-[#2b2445] border-[#4d3c72]",
                    }[card.tone] || "")
                  }
                >
                  <FeatureIcon
                    name={
                      card.icon ||
                      target.features.find(
                        (feature) => feature.id === card.feature,
                      )?.icon
                    }
                  />
                </span>
                <ArrowUpRight
                  className="size-4 text-muted-foreground group-hover:text-primary"
                  aria-hidden="true"
                />
              </div>
              <div>
                <small>{card.label}</small>
                <strong>
                  <FormattedValue value={card.result} format={card.format} />
                </strong>
                {card.detail && <small className="mt-1">{card.detail}</small>}
              </div>
            </a>
          </Card>
        ))}
      </div>
      <SummaryPanels {...{ panels, target }} />
    </>
  );
}

export function SummaryPanels({ panels, target, compact = false }) {
  const link = useWorkspaceLink();
  return (
    <>
      {panels.length > 0 && (
        <div
          className={
            compact ? "mt-4 grid gap-3" : "mt-5 grid gap-4 xl:grid-cols-2"
          }
        >
          {panels.map((panel) => (
            <Card
              key={panel.title}
              className={
                !compact && panel.wide
                  ? "space-y-4 p-5 xl:col-span-2"
                  : "space-y-4 p-5"
              }
            >
              <div className="flex items-center justify-between gap-2">
                <h2>{panel.title}</h2>
                <a className="view-link" href={link(target.id, panel.feature)}>
                  View all{" "}
                  <ArrowUpRight className="size-4" aria-hidden="true" />
                </a>
              </div>
              {compact && panel.total > panel.items.length && (
                <p className="text-xs text-muted-foreground">
                  Showing {panel.items.length} of {panel.total} · View all to
                  search and page
                </p>
              )}
              {panel.items.length ? (
                <Table>
                  <TableHeader>
                    <TableRow>
                      {panel.columns.map((column) => (
                        <TableHead scope="col" key={column.label}>
                          {column.label}
                        </TableHead>
                      ))}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {panel.items.map((row) => (
                      <TableRow key={row.id} data-tone={toneName(row.rowTone)}>
                        {row.cells.map((value, index) => (
                          <TableCell key={index}>
                            {index === 0 && row.id ? (
                              <a
                                className="view-link"
                                href={link(target.id, panel.feature, row.id)}
                              >
                                <DisplayCell
                                  value={value}
                                  column={panel.columns[index]}
                                  overrideTone={row.tones[index]}
                                />
                              </a>
                            ) : (
                              <DisplayCell
                                value={value}
                                column={panel.columns[index]}
                                overrideTone={row.tones[index]}
                              />
                            )}
                          </TableCell>
                        ))}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              ) : (
                <p className="empty">No matching resources.</p>
              )}
            </Card>
          ))}
        </div>
      )}
    </>
  );
}

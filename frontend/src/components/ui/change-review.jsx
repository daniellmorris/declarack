import React from "react";
import { changedPaths } from "../../lib/workflow-values.mjs";
import {
  Alert,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "./primitives";
const show = (value) =>
  value === undefined ? "(absent)" : JSON.stringify(value, null, 2);
export default function ChangeReview({ value }) {
  if (!value) return null;
  const changes = changedPaths(value.before, value.after);
  return (
    <section className="my-5 space-y-3" aria-label="Change preview">
      <h2>Review changes</h2>
      {value.warnings?.map((warning) => (
        <Alert key={warning}>{warning}</Alert>
      ))}
      <p>
        {changes.length} changed paths.
        {value.version !== undefined && <> Preview version: {value.version}.</>}
      </p>
      <div className="overflow-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Path</TableHead>
              <TableHead>Before</TableHead>
              <TableHead>After</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {changes.map((change) => (
              <TableRow key={change.path}>
                <TableCell>{change.path}</TableCell>
                <TableCell>
                  <pre className="max-h-56 max-w-md overflow-auto whitespace-pre-wrap">
                    {show(change.before)}
                  </pre>
                </TableCell>
                <TableCell>
                  <pre className="max-h-56 max-w-md overflow-auto whitespace-pre-wrap">
                    {show(change.after)}
                  </pre>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      {!changes.length && <p>No changes.</p>}
    </section>
  );
}

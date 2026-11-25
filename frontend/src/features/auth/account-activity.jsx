import React, { useEffect, useState } from "react";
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

export default function AccountActivity({ api, users, revision, userId }) {
  const [events, setEvents] = useState(null),
    [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api("v1/users/activity", "GET", undefined, { signal: controller.signal })
      .then((result) => {
        if (!controller.signal.aborted) {
          setEvents(
            userId
              ? result.events.filter((event) => event.user_id === userId)
              : result.events,
          );
          setError("");
        }
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure.message);
      });
    return () => controller.abort();
  }, [api, revision, userId]);
  return (
    <Card className="space-y-3 p-4" aria-label="Account activity">
      <div className="page-head">
        <h2>Recent account activity</h2>
      </div>
      <p className="text-sm text-muted-foreground">
        {userId
          ? "This account’s changes among the latest 100 installation events."
          : "Latest 100 account changes."}{" "}
        The database retains up to 1,000 events; passwords and session tokens
        are excluded.
      </p>
      {error && <Alert variant="destructive">{error}</Alert>}
      {!events && !error && <p role="status">Loading account activity…</p>}
      {events?.length === 0 && <p>No account activity recorded.</p>}
      {events?.length > 0 && (
        <div className="overflow-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>When</TableHead>
                <TableHead>Actor</TableHead>
                <TableHead>Action</TableHead>
                <TableHead>Account</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {events.map((event, index) => (
                <TableRow key={index}>
                  <TableCell>
                    {new Date(event.at * 1000).toLocaleString()}
                  </TableCell>
                  <TableCell>
                    {event.actor.username || event.actor.type}
                  </TableCell>
                  <TableCell>{event.action}</TableCell>
                  <TableCell>
                    {users.find((user) => user.id === event.user_id)
                      ?.username || event.user_id}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </Card>
  );
}

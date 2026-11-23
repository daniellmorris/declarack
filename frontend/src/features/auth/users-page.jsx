import React, { useEffect, useState } from "react";
import AccountActivity from "./account-activity";
import ConfirmationDialog from "../../components/ui/confirmation-dialog";
import {
  Alert,
  Badge,
  Button,
  Card,
  Input,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/primitives";

const validPassword = (value) =>
  Array.from(value).length >= 12 && Array.from(value).length <= 1024;
const validUsername = (value) =>
  /^[A-Za-z0-9][A-Za-z0-9_.@-]{0,63}$/.test(value);
const date = (value) =>
  value == null ? "Never" : new Date(value * 1000).toLocaleString();

export default function UsersPage({ api }) {
  const [data, setData] = useState(null);
  const [activityVersion, setActivityVersion] = useState(0);
  const [selectedId, setSelectedId] = useState(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [resetPassword, setResetPassword] = useState("");
  const [pending, setPending] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const selected = data?.users.find((user) => user.id === selectedId);

  async function load() {
    setBusy(true);
    setError("");
    try {
      setData(await api("v1/users"));
    } catch (failure) {
      setError(failure.message || "Unable to load administrators.");
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    let active = true;
    setBusy(true);
    api("v1/users")
      .then((result) => {
        if (active) setData(result);
      })
      .catch((failure) => {
        if (active)
          setError(failure.message || "Unable to load administrators.");
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [api]);

  async function create(event) {
    event.preventDefault();
    if (busy || !validUsername(username) || !validPassword(password)) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const { user } = await api("v1/users", "POST", {
        username: username.toLowerCase(),
        password,
      });
      setData((previous) => ({
        ...previous,
        users: [...previous.users, user],
      }));
      setUsername("");
      setPassword("");
      setResetPassword("");
      setSelectedId(user.id);
      setMessage("Administrator created.");
      setActivityVersion((value) => value + 1);
    } catch (failure) {
      setError(failure.message || "Unable to create administrator.");
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    if (busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const path = `v1/users/${encodeURIComponent(pending.id)}`;
      const result = await api(
        pending.kind === "revoke" ? `${path}/revoke-sessions` : path,
        pending.kind === "revoke" ? "POST" : "PATCH",
        pending.kind === "password"
          ? { password: resetPassword }
          : pending.kind === "revoke"
            ? {}
            : { disabled: pending.disabled },
      );
      if (
        pending.id === data.current_user_id &&
        (pending.kind === "password" || pending.kind === "revoke")
      ) {
        setResetPassword("");
        setPending(null);
        window.dispatchEvent(new Event("declarack-session-expired"));
        return;
      }
      if (result.user)
        setData((previous) => ({
          ...previous,
          users: previous.users.map((user) =>
            user.id === result.user.id ? result.user : user,
          ),
        }));
      setResetPassword("");
      setPending(null);
      setMessage("Administrator updated.");
      setActivityVersion((value) => value + 1);
    } catch (failure) {
      setError(failure.message || "Unable to update administrator.");
      setPending(null);
      setResetPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="page-head">
        <h1>Administrators</h1>
        <Button asChild variant="outline">
          <a href="#/settings">Configuration &amp; history</a>
        </Button>
      </div>
      <div className="grid gap-4">
        <Alert>
          All administrators have full installation, credential and workload
          access. Accounts are stored in the database separately from YAML
          configuration. Usernames cannot be changed.
        </Alert>
        {error && (
          <Alert role="alert" variant="destructive">
            {error}
          </Alert>
        )}
        {message && <Alert>{message}</Alert>}
        <Card className="detail-body">
          <div className="row-actions">
            <h2>Administrator accounts</h2>
            <Button variant="outline" disabled={busy} onClick={load}>
              Refresh
            </Button>
          </div>
          {!data ? (
            <Alert>
              {busy
                ? "Loading administrators…"
                : "Administrator list unavailable. Retry with Refresh."}
            </Alert>
          ) : (
            <>
              <Table aria-label="Administrators">
                <TableHeader>
                  <TableRow>
                    <TableHead>Username</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Created</TableHead>
                    <TableHead>Last sign in</TableHead>
                    <TableHead>Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.users.map((user) => (
                    <TableRow key={user.id}>
                      <TableCell>
                        {user.username}
                        {user.id === data.current_user_id ? " (You)" : ""}
                      </TableCell>
                      <TableCell>
                        <Badge variant={user.disabled ? "muted" : "active"}>
                          {user.disabled ? "Disabled" : "Active"}
                        </Badge>
                      </TableCell>
                      <TableCell>{date(user.created)}</TableCell>
                      <TableCell>{date(user.last_login)}</TableCell>
                      <TableCell>
                        <Button
                          variant="outline"
                          disabled={busy}
                          aria-label={`Manage ${user.username}`}
                          onClick={() => {
                            setSelectedId(user.id);
                            setResetPassword("");
                            setMessage("");
                          }}
                        >
                          Manage
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              {data.users.length === 0 && (
                <Alert>No administrators found.</Alert>
              )}
            </>
          )}
        </Card>
        {selected && (
          <Card className="detail-body">
            <h2>Manage {selected.username}</h2>
            <p>Administrator · {selected.disabled ? "Disabled" : "Active"}</p>
            <form
              className="editor-form"
              onSubmit={(event) => {
                event.preventDefault();
                if (!busy && validPassword(resetPassword))
                  setPending({
                    id: selected.id,
                    kind: "password",
                    title: `Reset password for ${selected.username}?`,
                  });
              }}
            >
              <label>
                New password
                <Input
                  type="password"
                  autoComplete="new-password"
                  required
                  minLength={12}
                  maxLength={1024}
                  disabled={busy}
                  value={resetPassword}
                  onChange={(event) => setResetPassword(event.target.value)}
                />
              </label>
              <p className="text-sm text-muted-foreground">
                Use 12–1024 characters.
              </p>
              <Button disabled={busy || !validPassword(resetPassword)}>
                Reset password
              </Button>
            </form>
            <div className="row-actions">
              <Button
                variant={selected.disabled ? "outline" : "destructive"}
                disabled={busy || selected.id === data.current_user_id}
                onClick={() =>
                  setPending({
                    id: selected.id,
                    kind: "disabled",
                    disabled: !selected.disabled,
                    title: `${selected.disabled ? "Enable" : "Disable"} ${selected.username}?`,
                  })
                }
              >
                {selected.disabled ? "Enable account" : "Disable account"}
              </Button>
              <Button
                variant="outline"
                disabled={busy}
                onClick={() =>
                  setPending({
                    id: selected.id,
                    kind: "revoke",
                    title: `Revoke sessions for ${selected.username}?`,
                  })
                }
              >
                Revoke sessions
              </Button>
              <Button
                variant="ghost"
                disabled={busy}
                onClick={() => {
                  setSelectedId(null);
                  setResetPassword("");
                }}
              >
                Close editor
              </Button>
            </div>
            {selected.id === data.current_user_id && (
              <p className="text-sm text-muted-foreground">
                You cannot disable your own account. Resetting your password or
                revoking your sessions will require you to sign in again.
              </p>
            )}
          </Card>
        )}
        {data && (
          <Card className="detail-body">
            <h2>Create administrator</h2>
            <form className="editor-form" onSubmit={create}>
              <label>
                Username
                <Input
                  autoComplete="off"
                  minLength={1}
                  maxLength={64}
                  pattern={"[A-Za-z0-9][A-Za-z0-9_.@\\-]{0,63}"}
                  required
                  disabled={busy}
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                />
              </label>
              <p className="text-sm text-muted-foreground">
                Use 1–64 characters, starting with a letter or number, followed
                by letters, numbers, _, ., @ or -. Usernames are saved in
                lowercase.
              </p>
              <label>
                Password
                <Input
                  type="password"
                  autoComplete="new-password"
                  required
                  minLength={12}
                  maxLength={1024}
                  disabled={busy}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                />
              </label>
              <p className="text-sm text-muted-foreground">
                Use 12–1024 characters. This account will have full
                administrator access.
              </p>
              <Button
                disabled={
                  busy || !validUsername(username) || !validPassword(password)
                }
              >
                Create administrator
              </Button>
            </form>
          </Card>
        )}
      </div>
      {data && (
        <AccountActivity
          api={api}
          users={data.users}
          revision={activityVersion}
        />
      )}
      {pending && (
        <ConfirmationDialog
          title={pending.title}
          busy={busy}
          onCancel={() => setPending(null)}
        >
          <p>
            {pending.kind === "password"
              ? "The current password will be replaced and all sessions for this administrator will be signed out."
              : pending.kind === "revoke"
                ? "All existing sessions for this administrator will be signed out."
                : pending.disabled
                  ? "This administrator will no longer be able to sign in."
                  : "This administrator will regain full access."}
          </p>
          {pending.id === data.current_user_id &&
            (pending.kind === "password" || pending.kind === "revoke") && (
              <p className="mt-2 text-sm">
                You will be signed out immediately.
              </p>
            )}
          <div className="row-actions mt-4">
            <Button
              data-dialog-cancel
              variant="outline"
              disabled={busy}
              onClick={() => setPending(null)}
            >
              Cancel
            </Button>
            <Button variant="destructive" disabled={busy} onClick={confirm}>
              {busy ? "Updating…" : "Confirm"}
            </Button>
          </div>
        </ConfirmationDialog>
      )}
    </>
  );
}

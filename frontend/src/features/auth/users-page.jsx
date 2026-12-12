import React, { useEffect, useState } from "react";
import RoleChoices from "./role-choices";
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

export default function UsersPage({ api, item, revision, canManage = true }) {
  const creating = item === "~new";
  const [roleDefinitions, setRoleDefinitions] = useState([]);
  const [roleIds, setRoleIds] = useState([]);
  const [rolesReady, setRolesReady] = useState(false);
  const [roleError, setRoleError] = useState("");
  const [resetOpen, setResetOpen] = useState(false);
  const [data, setData] = useState(null);
  const [activityVersion, setActivityVersion] = useState(0);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [resetPassword, setResetPassword] = useState("");
  const [pending, setPending] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const selected = data?.users.find((user) => user.id === item);

  const editable =
    (data?.can_manage ?? canManage) && selected?.manageable !== false;
  const roleLabel = (ids) =>
    (ids || ["administrator"])
      .map(
        (id) =>
          roleDefinitions.find((role) => role.id === id)?.label ||
          (id === "administrator" ? "Administrator" : id),
      )
      .join(", ");
  useEffect(() => {
    let active = true;
    setRolesReady(false);
    setRoleError("");
    api("v1/roles")
      .then((result) => {
        if (!active) return;
        setRoleDefinitions(result.roles);
        setRolesReady(true);
        if (creating) setRoleIds([]);
      })
      .catch((failure) => {
        if (active) setRoleError(failure.message);
      });
    return () => {
      active = false;
    };
  }, [api, creating, revision]);
  useEffect(() => {
    if (creating) return;
    let active = true;
    setBusy(true);
    api("v1/users")
      .then((result) => {
        if (active) {
          setData(result);
          if (item)
            setRoleIds(
              result.users.find((user) => user.id === item)?.roles || [],
            );
          setError("");
        }
      })
      .catch((failure) => {
        if (active) setError(failure.message || "Unable to load users.");
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [api, revision, creating]);

  async function create(event) {
    event.preventDefault();
    if (
      busy ||
      !canManage ||
      !rolesReady ||
      !roleIds.length ||
      !validUsername(username) ||
      !validPassword(password)
    )
      return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const { user } = await api("v1/users", "POST", {
        username: username.toLowerCase(),
        password,
        roles: roleIds,
      });
      setUsername("");
      setPassword("");
      setResetPassword("");
      window.location.hash = "#/settings/~users/" + encodeURIComponent(user.id);
    } catch (failure) {
      setError(failure.message || "Unable to create user.");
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
        pending.kind === "roles"
          ? { roles: pending.roles }
          : pending.kind === "password"
            ? { password: resetPassword }
            : pending.kind === "revoke"
              ? {}
              : { disabled: pending.disabled },
      );
      if (
        pending.id === data.current_user_id &&
        (pending.kind === "password" ||
          pending.kind === "revoke" ||
          pending.kind === "roles")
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
      setResetOpen(false);
      setMessage("User updated.");
      setActivityVersion((value) => value + 1);
    } catch (failure) {
      setError(failure.message || "Unable to update user.");
      setPending(null);
      setResetPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {item && (
        <a className="view-link back-link" href="#/settings/~users">
          ← Back to users
        </a>
      )}
      <div className="page-head">
        <h1>
          {creating
            ? "Create user"
            : item
              ? selected?.username || "User details"
              : "Users"}
        </h1>
        {!item && canManage && (
          <Button asChild>
            <a href="#/settings/~users/~new">Create user</a>
          </Button>
        )}
      </div>
      <div className="grid gap-4">
        <Alert>
          Roles grant operations on specific targets. Role definitions apply
          when configuration is activated; account role assignments apply
          immediately.
        </Alert>
        {roleError && (
          <Alert variant="destructive" role="alert">
            {roleError}
          </Alert>
        )}
        {error && (
          <Alert role="alert" variant="destructive">
            {error}
          </Alert>
        )}
        {message && <Alert>{message}</Alert>}
        {!item && (
          <Card className="detail-body">
            <h2>User accounts</h2>
            {!data ? (
              <Alert>
                {busy
                  ? "Loading users…"
                  : "User list unavailable. Retry with the top-level Refresh."}
              </Alert>
            ) : (
              <>
                <Table aria-label="Users">
                  <TableHeader>
                    <TableRow>
                      <TableHead>Username</TableHead>
                      <TableHead>Roles</TableHead>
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
                          <a
                            className="view-link"
                            href={
                              "#/settings/~users/" + encodeURIComponent(user.id)
                            }
                          >
                            {user.username}
                          </a>
                          {user.id === data.current_user_id && (
                            <Badge className="ml-2">You</Badge>
                          )}
                        </TableCell>
                        <TableCell>{roleLabel(user.roles)}</TableCell>
                        <TableCell>
                          <Badge variant={user.disabled ? "muted" : "active"}>
                            {user.disabled ? "Disabled" : "Active"}
                          </Badge>
                        </TableCell>
                        <TableCell>{date(user.created)}</TableCell>
                        <TableCell>{date(user.last_login)}</TableCell>
                        <TableCell>
                          <Button asChild variant="outline">
                            <a
                              href={
                                "#/settings/~users/" +
                                encodeURIComponent(user.id)
                              }
                              aria-label={
                                (user.manageable === false
                                  ? "View "
                                  : "Manage ") + user.username
                              }
                            >
                              {user.manageable === false ? "View" : "Manage"}
                            </a>
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                {data.users.length === 0 && <Alert>No users found.</Alert>}
              </>
            )}
          </Card>
        )}
        {item && !creating && !data && !error && (
          <p role="status">Loading user…</p>
        )}
        {item && !creating && data && !selected && (
          <Alert>User not found. Return to the user list.</Alert>
        )}
        {selected && (
          <Card className="detail-body">
            <h2>Account summary</h2>
            <dl className="detail-grid">
              <div>
                <dt>Username</dt>
                <dd>
                  {selected.username}{" "}
                  {selected.id === data.current_user_id && <Badge>You</Badge>}
                </dd>
              </div>
              <div>
                <dt>Access</dt>
                <dd>{roleLabel(selected.roles)}</dd>
              </div>
              <div>
                <dt>Status</dt>
                <dd>
                  <Badge variant={selected.disabled ? "muted" : "active"}>
                    {selected.disabled ? "Disabled" : "Active"}
                  </Badge>
                </dd>
              </div>
              <div>
                <dt>Created</dt>
                <dd>{date(selected.created)}</dd>
              </div>
              <div>
                <dt>Last sign in</dt>
                <dd>{date(selected.last_login)}</dd>
              </div>
            </dl>
            {editable && (
              <section className="mt-6 space-y-3 border-t border-border pt-4">
                <h2>Roles</h2>
                <RoleChoices
                  definitions={roleDefinitions}
                  value={roleIds}
                  onChange={setRoleIds}
                  disabled={busy || !rolesReady}
                />
                <Button
                  disabled={
                    busy ||
                    !rolesReady ||
                    !roleIds.length ||
                    JSON.stringify(roleIds.slice().sort()) ===
                      JSON.stringify((selected.roles || []).slice().sort())
                  }
                  onClick={() =>
                    setPending({
                      id: selected.id,
                      kind: "roles",
                      roles: roleIds,
                      title: `Change roles for ${selected.username}?`,
                    })
                  }
                >
                  Apply role assignments
                </Button>
              </section>
            )}
            {editable && (
              <section className="mt-6 space-y-3 border-t border-border pt-4">
                <h2>Password</h2>
                {!resetOpen ? (
                  <Button variant="outline" onClick={() => setResetOpen(true)}>
                    Reset password
                  </Button>
                ) : (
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
                        onChange={(event) =>
                          setResetPassword(event.target.value)
                        }
                      />
                    </label>
                    <p className="text-sm text-muted-foreground">
                      Use 12–1024 characters.
                    </p>
                    <div className="row-actions">
                      <Button disabled={busy || !validPassword(resetPassword)}>
                        Reset password
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        disabled={busy}
                        onClick={() => {
                          setResetOpen(false);
                          setResetPassword("");
                        }}
                      >
                        Cancel
                      </Button>
                    </div>
                  </form>
                )}
              </section>
            )}
            {editable && (
              <section className="mt-6 space-y-3 border-t border-border pt-4">
                <h2>Access</h2>
                <p>
                  Disabling blocks sign-in and signs out existing sessions. The
                  account and its activity are retained.
                </p>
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
                </div>
              </section>
            )}
            {editable && (
              <section className="mt-6 space-y-3 border-t border-border pt-4">
                <h2>Sessions</h2>
                <p>
                  Sign this user out on every device. They can sign in again if
                  the account remains active.
                </p>
                <div className="row-actions">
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
                    Sign out all sessions
                  </Button>
                </div>
              </section>
            )}
            {editable && selected.id === data.current_user_id && (
              <p className="text-sm text-muted-foreground">
                You cannot disable your own account. Resetting your password or
                revoking your sessions will require you to sign in again.
              </p>
            )}
          </Card>
        )}
        {creating && !canManage && (
          <Alert>Permission denied for user creation.</Alert>
        )}
        {creating && canManage && (
          <Card className="detail-body">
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
                Use 12–1024 characters. Access is determined by the selected
                roles.
              </p>
              {!rolesReady && !roleError && <p role="status">Loading roles…</p>}
              {rolesReady &&
                !roleDefinitions.some((role) => !role.protected) && (
                  <Alert>
                    Administrator is the only available role.{" "}
                    <a className="view-link" href="#/settings/~roles">
                      Create a limited role
                    </a>{" "}
                    to grant access to specific targets and operations.
                  </Alert>
                )}
              <RoleChoices
                definitions={roleDefinitions}
                value={roleIds}
                onChange={setRoleIds}
                disabled={busy || !rolesReady}
              />
              <div className="row-actions">
                <Button
                  disabled={
                    busy ||
                    !rolesReady ||
                    !roleIds.length ||
                    !validUsername(username) ||
                    !validPassword(password)
                  }
                >
                  Create user
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy}
                  onClick={() => {
                    window.location.hash = "#/settings/~users";
                  }}
                >
                  Cancel
                </Button>
              </div>
            </form>
          </Card>
        )}
      </div>
      {!creating && data && (!item || selected) && (
        <details open={Boolean(item)} className="mt-4">
          <summary className="mb-3 cursor-pointer text-sm font-medium">
            Account activity
          </summary>
          <AccountActivity
            api={api}
            users={data.users}
            userId={selected?.id}
            revision={String(revision) + ":" + activityVersion}
          />
        </details>
      )}
      {!item && (
        <p className="mt-4 text-sm text-muted-foreground">
          Accounts are stored separately from YAML configuration. Usernames
          cannot be changed.
        </p>
      )}
      {pending && (
        <ConfirmationDialog
          title={pending.title}
          busy={busy}
          onCancel={() => setPending(null)}
        >
          <p>
            {pending.kind === "roles"
              ? "New roles take effect immediately and existing sessions will be signed out."
              : pending.kind === "password"
                ? "The current password will be replaced and all sessions for this user will be signed out."
                : pending.kind === "revoke"
                  ? "All existing sessions for this user will be signed out."
                  : pending.disabled
                    ? "This user will no longer be able to sign in."
                    : "This user will regain full access."}
          </p>
          {pending.id === data.current_user_id &&
            (pending.kind === "password" ||
              pending.kind === "revoke" ||
              pending.kind === "roles") && (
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

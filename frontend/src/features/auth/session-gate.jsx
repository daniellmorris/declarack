import React, {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { Alert, Button, Card, Input } from "../../components/ui/primitives";

import { workspaceRoute } from "../../lib/workspace-route.mjs";
import { DraftNavigation, confirmDiscard } from "../../app/draft-navigation";

const AccountSession = createContext(null);

export function SessionControls() {
  const session = useContext(AccountSession);
  const drafts = useContext(DraftNavigation);
  if (!session || session.demo) return null;
  return (
    <div className="flex shrink-0 items-center gap-2 text-sm">
      <span className="hidden md:inline" title="Signed-in user">
        {session.user.username}
      </span>
      <Button
        variant="outline"
        disabled={session.busy}
        onClick={() => {
          if (session.anonymous) session.signin();
          else if (confirmDiscard(drafts)) session.logout();
        }}
      >
        {session.anonymous ? "Sign in" : "Sign out"}
      </Button>
      {session.error && (
        <span role="alert" className="text-xs text-destructive">
          {session.error}
        </span>
      )}
    </div>
  );
}

export default function SessionGate({ api, onSession, children }) {
  const [session, setSession] = useState(null);
  const [showLogin, setShowLogin] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const generation = useRef(0);
  const callback = useRef(onSession);
  callback.current = onSession;

  async function request(path, method, body) {
    const version = ++generation.current;
    setBusy(true);
    setError("");
    try {
      const snapshot = await api(path, method, body);
      if (version !== generation.current) return;
      callback.current(snapshot);
      setSession(snapshot);
      setShowLogin(false);
      setPassword("");
    } catch (failure) {
      if (version === generation.current)
        setError(failure.message || "Unable to reach Declarack.");
    } finally {
      if (version === generation.current) setBusy(false);
    }
  }

  useEffect(() => {
    const expired = () => {
      generation.current++;
      const snapshot = { authenticated: false, demo: false };
      setSession(snapshot);
      setPassword("");
      setBusy(false);
      setError("Your session has expired. Sign in again.");
      callback.current(snapshot);
    };
    window.addEventListener("declarack-session-expired", expired);
    request("v1/auth/session");
    return () => {
      generation.current++;
      window.removeEventListener("declarack-session-expired", expired);
    };
  }, [api]);

  async function logout() {
    const version = ++generation.current;
    setBusy(true);
    setError("");
    try {
      await api("v1/auth/logout", "POST", {});
      if (version !== generation.current) return;
      const snapshot = await api("v1/auth/session");
      if (version !== generation.current) return;
      callback.current(snapshot);
      setSession(snapshot);
      setPassword("");
    } catch (failure) {
      if (version === generation.current)
        setError(failure.message || "Sign out failed. Try again.");
    } finally {
      if (version === generation.current) setBusy(false);
    }
  }

  useEffect(() => {
    if (!session?.authenticated || session.demo || !session.expires_at) return;
    const expire = () =>
      window.dispatchEvent(new Event("declarack-session-expired"));
    const remaining = session.expires_at * 1000 - Date.now();
    const timer = setTimeout(expire, Math.max(0, remaining));
    const visible = () => {
      if (
        document.visibilityState === "visible" &&
        Date.now() >= session.expires_at * 1000
      )
        expire();
    };
    document.addEventListener("visibilitychange", visible);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", visible);
    };
  }, [session]);

  if (session?.authenticated || (session?.anonymous && !showLogin))
    return (
      <AccountSession.Provider
        key={session.user.id}
        value={{
          ...session,
          logout,
          signin: () => setShowLogin(true),
          busy,
          error,
        }}
      >
        {children}
      </AccountSession.Provider>
    );

  return (
    <main className="grid min-h-screen place-items-center bg-canvas p-6">
      <Card className="w-full max-w-sm space-y-5 p-6">
        <h1 className="text-2xl font-semibold">Sign in to Declarack</h1>
        {session?.anonymous && (
          <Button
            variant="outline"
            onClick={() => {
              if (workspaceRoute().parts[0] === "settings")
                window.location.hash = "#/";
              setShowLogin(false);
            }}
          >
            Back to public dashboards
          </Button>
        )}
        {error && (
          <Alert role="alert" variant="destructive">
            {error}
          </Alert>
        )}
        {!session ? (
          <>
            {busy ? (
              <Alert>Checking your session…</Alert>
            ) : (
              <Button onClick={() => request("v1/auth/session")}>
                Retry session check
              </Button>
            )}
          </>
        ) : (
          <form
            className="grid gap-4"
            onSubmit={(event) => {
              event.preventDefault();
              if (!busy)
                request("v1/auth/login", "POST", { username, password });
            }}
          >
            <label className="grid gap-2">
              Username
              <Input
                autoComplete="username"
                required
                disabled={busy}
                value={username}
                onChange={(event) => setUsername(event.target.value)}
              />
            </label>
            <label className="grid gap-2">
              Password
              <Input
                type="password"
                autoComplete="current-password"
                required
                disabled={busy}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </label>
            <Button type="submit" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"}
            </Button>
          </form>
        )}
      </Card>
    </main>
  );
}

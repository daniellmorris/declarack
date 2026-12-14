import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import SessionGate, { SessionControls } from "./features/auth/session-gate";
import ConfiguredDashboard from "./app/dashboard-shell";
import "./style.css";
import { Alert } from "./components/ui/primitives";

let csrfToken = "";

async function api(path, method = "GET", body, options = {}) {
  const requestCSRF = csrfToken;
  const response = await fetch(import.meta.env.BASE_URL + "api/" + path, {
    ...options,
    method,
    headers:
      method === "GET"
        ? {}
        : {
            "Content-Type": "application/json",
            "X-Declarack-Action": "1",
            "X-Declarack-CSRF": requestCSRF,
          },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (
      response.status === 401 &&
      requestCSRF === csrfToken &&
      path !== "v1/auth/login" &&
      path !== "v1/auth/session"
    ) {
      csrfToken = "";
      window.dispatchEvent(new Event("declarack-session-expired"));
    }
    if (response.status === 403 && path !== "v1/targets")
      window.dispatchEvent(new Event("declarack-permissions-changed"));
    const error = new Error(
      [data.error || "Request failed (" + response.status + ").", data.output]
        .filter(Boolean)
        .join("\n"),
    );
    error.details = data;
    error.status = response.status;
    throw error;
  }
  return data;
}

function Bootstrap() {
  const [configuration, setConfiguration] = useState(null);
  const [failure, setFailure] = useState("");
  const [reloadNotice, setReloadNotice] = useState("");
  const reload = async (notice = "") => {
    const next = await api("v1/targets");
    if (typeof notice === "string" && notice) setReloadNotice(notice);
    setConfiguration(next);
  };
  useEffect(() => {
    const refresh = () => reload().catch((error) => setFailure(error.message));
    refresh();
    const clearNotice = () => setReloadNotice("");
    window.addEventListener("hashchange", clearNotice);
    window.addEventListener("declarack-permissions-changed", refresh);
    return () => {
      window.removeEventListener("hashchange", clearNotice);
      window.removeEventListener("declarack-permissions-changed", refresh);
    };
  }, []);
  useEffect(() => {
    if (!configuration?.authorization_revision) return;
    const timer = setInterval(
      () =>
        api("v1/auth/session")
          .then((session) => {
            if (
              session.authorization_revision !==
              configuration.authorization_revision
            )
              return reload();
          })
          .catch(() => {}),
      30000,
    );
    return () => clearInterval(timer);
  }, [configuration?.authorization_revision]);
  if (
    !configuration ||
    (!configuration.targets?.length &&
      !configuration.pages?.length &&
      !configuration.capabilities?.["checks.read"] &&
      !configuration.settings)
  )
    return (
      <main>
        <Alert
          variant={failure ? "destructive" : "default"}
          role={failure ? "alert" : "status"}
        >
          {failure ||
            (configuration
              ? "No permitted targets are configured for this account."
              : "Loading dashboard…")}
        </Alert>
        {configuration && <SessionControls />}
      </main>
    );
  return (
    <ConfiguredDashboard
      key={configuration.authorization_revision || "default"}
      settingsSections={configuration.settings_sections}
      capabilities={configuration.capabilities}
      targets={configuration.targets}
      pages={configuration.pages || []}
      environments={configuration.environments || []}
      batches={configuration.batches || []}
      api={api}
      settings={configuration.settings}
      reload={reload}
      reloadNotice={reloadNotice}
    />
  );
}

async function start() {
  if (import.meta.env.MODE === "demo") {
    const { startDemo } = await import("./demo/bootstrap");
    await startDemo();
  }
  const workerPath = navigator.serviceWorker?.controller
    ? new URL(navigator.serviceWorker.controller.scriptURL).pathname
    : "";
  if (
    import.meta.env.MODE !== "demo" &&
    workerPath.startsWith(import.meta.env.BASE_URL) &&
    /^demo-worker(?:-[\w-]+)?\.js$/.test(
      workerPath.slice(import.meta.env.BASE_URL.length),
    )
  ) {
    const registration = await navigator.serviceWorker.getRegistration(
      import.meta.env.BASE_URL,
    );
    await registration?.unregister();
    location.reload();
    return;
  }
  createRoot(document.getElementById("root")).render(
    <SessionGate
      api={api}
      onSession={(session) => {
        csrfToken = session.csrf_token || "";
      }}
    >
      <Bootstrap />
    </SessionGate>,
  );
}
start().catch((error) => {
  createRoot(document.getElementById("root")).render(
    <main>
      <Alert variant="destructive" role="alert">
        {error.message}
      </Alert>
    </main>,
  );
});

import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import SessionGate from "./features/auth/session-gate";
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
    const error = new Error(
      [data.error || "Request failed (" + response.status + ").", data.output]
        .filter(Boolean)
        .join("\n"),
    );
    error.details = data;
    throw error;
  }
  return data;
}

function Bootstrap() {
  const [configuration, setConfiguration] = useState(null);
  const [failure, setFailure] = useState("");
  const reload = () => api("v1/targets").then(setConfiguration);
  useEffect(() => {
    reload().catch((error) => setFailure(error.message));
  }, []);
  if (!configuration?.targets?.length)
    return (
      <main>
        <Alert
          variant={failure ? "destructive" : "default"}
          role={failure ? "alert" : "status"}
        >
          {failure ||
            (configuration
              ? "No dashboard targets are configured."
              : "Loading dashboard…")}
        </Alert>
      </main>
    );
  return (
    <ConfiguredDashboard
      targets={configuration.targets}
      pages={configuration.pages || []}
      environments={configuration.environments || []}
      batches={configuration.batches || []}
      api={api}
      settings={configuration.settings}
      legacyWorkspace={configuration.legacy_workspace}
      reload={reload}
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

import workerURL from "./worker.js?worker&url";

export async function startDemo() {
  if (!("serviceWorker" in navigator))
    throw new Error(
      "The browser demo requires service workers and HTTPS (or localhost).",
    );
  const registration = await navigator.serviceWorker.register(workerURL, {
    type: "module",
    scope: import.meta.env.BASE_URL,
    updateViaCache: "none",
  });
  const installing = registration.installing || registration.waiting;
  if (installing && installing.state !== "activated") {
    await new Promise((resolve, reject) => {
      const done = () => {
        if (!["activated", "redundant"].includes(installing.state)) return;
        clearTimeout(timeout);
        installing.removeEventListener("statechange", done);
        if (installing.state === "redundant")
          reject(new Error("Demo worker installation failed."));
        else resolve();
      };
      const timeout = setTimeout(() => {
        installing.removeEventListener("statechange", done);
        reject(
          new Error("Demo worker activation timed out. Reload this page."),
        );
      }, 15000);
      installing.addEventListener("statechange", done);
      done();
    });
  }
  if (
    navigator.serviceWorker.controller?.scriptURL !==
    new URL(workerURL, location.href).href
  ) {
    await new Promise((resolve, reject) => {
      const changed = () => {
        if (
          navigator.serviceWorker.controller?.scriptURL !==
          new URL(workerURL, location.href).href
        )
          return;
        clearTimeout(timeout);
        navigator.serviceWorker.removeEventListener(
          "controllerchange",
          changed,
        );
        resolve();
      };
      const timeout = setTimeout(() => {
        navigator.serviceWorker.removeEventListener(
          "controllerchange",
          changed,
        );
        reject(new Error("The demo worker did not start. Reload this page."));
      }, 15000);
      navigator.serviceWorker.addEventListener("controllerchange", changed);
      changed();
    });
  }
  const banner = document.createElement("aside");
  banner.setAttribute("aria-label", "Browser demo");
  banner.style.cssText =
    "position:relative;z-index:100;padding:8px 16px;background:#103b35;color:#d5fff1;text-align:center;font:13px system-ui";
  banner.append(
    "Browser demo · Simulated infrastructure · Saved only in this browser · Use example credentials only. ",
  );
  const button = document.createElement("button");
  button.textContent = "Reset demo";
  button.style.cssText =
    "text-decoration:underline;cursor:pointer;margin-left:8px";
  button.onclick = async () => {
    if (
      !window.confirm(
        "Reset this browser’s simulated resources and saved configuration?",
      )
    )
      return;
    const result = await fetch(
      new URL("api/v1/demo/reset", registration.scope),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      },
    );
    if (result.ok) {
      location.hash = "";
      location.reload();
    }
  };
  banner.append(button);
  document.body.prepend(banner);
}

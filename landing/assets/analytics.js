// Loaded only by tools/site.py in the assembled public website.
(() => {
  const id = document.currentScript?.dataset.measurementId;
  if (!/^G-[A-Z0-9]+$/.test(id || "")) return;
  const key = "declarack-public-analytics";
  const root = new URL("../", document.currentScript.src).pathname;
  const demo = location.pathname.startsWith(root + "demo/");
  let enabled = false;
  let loaded = false;
  let previousPage = "";
  window.dataLayer = window.dataLayer || [];
  function gtag() { window.dataLayer.push(arguments); }

  // Never send visitor-authored target IDs, resource IDs, titles or hash routes.
  function demoSection() {
    const parts = location.hash.slice(2).split("/");
    if (parts[0] === "environments" && parts[2] === "targets") parts.splice(0, 3);
    const known = new Set([
      "environments", "settings", "~targets", "~checks", "~runs",
      "services", "nodes", "tasks", "stacks", "containers", "images",
      "networks", "volumes", "configs", "secrets", "host_metrics",
    ]);
    if (known.has(parts[0])) return parts[0].replace("~", "");
    if (known.has(parts[1])) return parts[1].replace("~", "");
    return "workspace";
  }
  function pageLocation() {
    const url = new URL(location.origin + (demo ? root + "demo/" : location.pathname));
    // Retain only explicit campaign labels, never arbitrary query parameters.
    for (const field of ["utm_source", "utm_medium", "utm_campaign"]) {
      const value = new URLSearchParams(location.search).get(field);
      if (value && /^[a-zA-Z0-9_.-]{1,100}$/.test(value)) url.searchParams.set(field, value);
    }
    return url.href;
  }
  function track(name, params = {}) {
    if (enabled) gtag("event", name, { send_to: id, ...params });
  }
  function pageView() {
    if (!enabled) return;
    const section = demo ? demoSection() : "";
    const signature = location.pathname + section;
    if (signature === previousPage) return;
    previousPage = signature;
    const page = pageLocation();
    const title = demo ? "Declarack demo: " + section : "Declarack public site";
    gtag("set", { page_location: page, page_title: title });
    track("page_view", { page_location: page, page_title: title });
    if (demo) track("demo_navigation", { demo_section: section });
  }
  function start(consent) {
    enabled = true;
    window["ga-disable-" + id] = false;
    if (!loaded) {
      loaded = true;
      gtag("consent", "default", {
        analytics_storage: "denied", ad_storage: "denied",
        ad_user_data: "denied", ad_personalization: "denied",
      });
      if (consent === "granted")
        gtag("consent", "update", { analytics_storage: "granted" });
      gtag("js", new Date());
      let referrer = "";
      try { referrer = new URL(document.referrer).origin; } catch { /* No referrer. */ }
      gtag("config", id, {
        send_page_view: false, allow_google_signals: false,
        allow_ad_personalization_signals: false,
        page_location: pageLocation(), page_referrer: referrer,
        page_title: demo ? "Declarack demo" : "Declarack public site",
        cookie_path: root,
      });
      const script = document.createElement("script");
      script.async = true;
      script.src = "https://www.googletagmanager.com/gtag/js?id=" + id;
      document.head.append(script);
    } else {
      gtag("consent", "update", { analytics_storage: consent });
    }
    const opening = previousPage === "";
    pageView();
    if (demo && opening) track("demo_opened");
  }
  function clearCookies() {
    for (const cookie of document.cookie.split(";")) {
      const name = cookie.trim().split("=")[0];
      if (name !== "_ga" && name !== "_ga_" + id.slice(2).replaceAll("-", "_")) continue;
      const domains = location.hostname.split(".");
      for (let i = 0; i < domains.length; i++) {
        const domain = domains.slice(i).join(".");
        document.cookie = `${name}=; Max-Age=0; Path=${root}; Domain=${domain}`;
      }
      document.cookie = `${name}=; Max-Age=0; Path=${root}`;
    }
  }
  function choose(value) {
    try { localStorage.setItem(key, value); } catch { /* Session-only choice. */ }
    panel.hidden = true;
    if (value === "disabled") {
      enabled = false;
      previousPage = "";
      window["ga-disable-" + id] = true;
      if (loaded) gtag("consent", "update", { analytics_storage: "denied" });
    } else {
      start(value === "granted" ? "granted" : "denied");
    }
    if (value !== "granted") clearCookies();
  }
  const panel = document.createElement("aside");
  panel.setAttribute("aria-label", "Analytics preferences");
  panel.style.cssText = "position:fixed;bottom:48px;left:16px;right:16px;max-width:560px;z-index:10000;padding:16px;background:#14252a;color:#fff;border:1px solid #8ab5ab;border-radius:8px;font:14px/1.5 system-ui";
  panel.append("Google Analytics receives limited cookieless measurements of visits and demo navigation by default, including when you reject analytics cookies. Allow cookies for fuller measurement, or turn off all analytics. Configuration and form contents are excluded. ");
  const privacy = document.createElement("a");
  privacy.href = "https://policies.google.com/technologies/partner-sites";
  privacy.textContent = "Google privacy policy";
  privacy.style.color = "#a4f0d1";
  panel.append(privacy, document.createElement("br"));
  for (const [label, value] of [["Allow analytics cookies", "granted"], ["Reject analytics cookies", "cookies_denied"], ["Turn off all analytics", "disabled"]]) {
    const button = document.createElement("button");
    button.textContent = label;
    button.style.cssText = "margin:12px 12px 0 0;padding:6px 12px;background:#fff;color:#14252a;border:1px solid #8ab5ab;border-radius:4px;cursor:pointer";
    if (value === "disabled") {
      button.style.cssText = "display:block;margin-top:12px;padding:6px 0;background:transparent;color:#c6d9d4;border:0;font:inherit;text-decoration:underline;text-underline-offset:3px;cursor:pointer";
    }
    button.onclick = () => choose(value);
    panel.append(button);
  }
  const preferences = document.createElement("button");
  preferences.textContent = "Analytics preferences";
  preferences.style.cssText = "position:fixed;bottom:8px;left:16px;z-index:10000;padding:6px 10px;background:#14252a;color:#fff;border:1px solid #8ab5ab;border-radius:4px;font:12px system-ui;cursor:pointer";
  preferences.onclick = () => { panel.hidden = !panel.hidden; };
  document.body.append(panel, preferences);
  let saved;
  try { saved = localStorage.getItem(key); } catch { /* Ask for this visit. */ }
  // A previous "Decline" meant no collection: never reinterpret it as cookie-only rejection.
  if (saved === "denied") saved = "disabled";
  panel.hidden = ["granted", "cookies_denied", "disabled"].includes(saved);
  if (saved === "disabled") window["ga-disable-" + id] = true;
  else start(saved === "granted" ? "granted" : "denied");
  window.addEventListener("hashchange", pageView);
  document.addEventListener("click", (event) => {
    const anchor = event.target.closest("a[href]");
    if (!anchor) return;
    const url = new URL(anchor.href, location.href);
    if (url.origin !== location.origin) return;
    if (url.pathname.startsWith(root + "demo/") && !demo) track("demo_clicked");
    else if (url.pathname.startsWith(root + "docs/start/quickstart/")) track("installation_clicked");
    else if (url.pathname.startsWith(root + "docs/")) track("documentation_clicked");
  });
})();

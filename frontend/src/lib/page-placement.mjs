export function pageLink(id, environmentId = "root") {
  return (
    "#/environments/" +
    encodeURIComponent(environmentId) +
    "/pages/" +
    encodeURIComponent(id)
  );
}

export function resolvePage(pages, environments, id, environmentId) {
  const page = pages.find((page) => page.id === id);
  if (!page) return null;
  const environment = environments.find(
    (environment) => environment.id === (environmentId || "root"),
  );
  return environment?.pages.includes(id) ? page : null;
}

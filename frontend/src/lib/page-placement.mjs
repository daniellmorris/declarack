export function pageLink(id, environmentId) {
  return environmentId
    ? "#/environments/" +
        encodeURIComponent(environmentId) +
        "/pages/" +
        encodeURIComponent(id)
    : "#/~pages/" + encodeURIComponent(id);
}

export function resolvePage(pages, environments, id, environmentId) {
  const page = pages.find((page) => page.id === id);
  if (!page) return null;
  if (environmentId !== undefined) {
    const environment = environments.find(
      (environment) => environment.id === environmentId,
    );
    return environment?.pages.includes(id) ? page : null;
  }
  return page.top_level !== false ? page : null;
}

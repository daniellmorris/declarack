// A demo worker owns only API requests beneath its own deployment directory.
export function apiRoute(requestURL, scope) {
  const api = new URL("api/", scope);
  const request = new URL(requestURL);
  return request.origin === api.origin &&
    request.pathname.startsWith(api.pathname)
    ? request.pathname.slice(api.pathname.length)
    : null;
}

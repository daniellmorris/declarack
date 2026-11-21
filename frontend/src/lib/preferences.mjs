// Copy previous-brand preferences once; all subsequent writes use Declarack keys.
export function readPreference(key, storage = localStorage) {
  const current = storage.getItem(key);
  if (current !== null) return current;
  const previous = storage.getItem(key.replace(/^declarack-/, "swarmdeck-"));
  if (previous !== null) storage.setItem(key, previous);
  return previous;
}

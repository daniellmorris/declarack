// One read at a time. Hidden tabs never start collection; missed ticks do not queue.
export function startAutoRefresh({
  seconds,
  read,
  visible = () => document.visibilityState === "visible",
  schedule = setInterval,
  cancel = clearInterval,
  onError = () => {},
}) {
  if (!seconds) return () => {};
  let active = true,
    busy = false;
  const timer = schedule(async () => {
    if (!active || busy || !visible()) return;
    busy = true;
    try {
      await read();
    } catch (error) {
      onError(error);
    } finally {
      busy = false;
    }
  }, seconds * 1000);
  return () => {
    active = false;
    cancel(timer);
  };
}

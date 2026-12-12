import { createContext, useContext, useLayoutEffect } from "react";

export const DraftNavigation = createContext(null);

export function useDraftNavigation(dirty) {
  const drafts = useContext(DraftNavigation);
  useLayoutEffect(() => {
    if (!dirty || !drafts) return;
    const draft = {};
    drafts.add(draft);
    const warn = (event) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => {
      drafts.delete(draft);
      window.removeEventListener("beforeunload", warn);
    };
  }, [dirty, drafts]);
}

export function confirmDiscard(drafts) {
  return (
    !drafts?.size ||
    window.confirm("Discard unsaved changes and leave this page?")
  );
}

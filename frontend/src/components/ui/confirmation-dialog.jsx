import React, { useEffect, useId, useRef } from "react";

// Native modal dialogs provide focus containment, Escape handling and an inert background.
export default function ConfirmationDialog({
  modal = true,
  title,
  busy,
  onCancel,
  children,
}) {
  const ref = useRef(null);
  const titleId = useId();
  useEffect(() => {
    if (!modal) return;
    const dialog = ref.current;
    const previous = document.activeElement;
    dialog.showModal();
    dialog.querySelector("[data-dialog-cancel]")?.focus();
    return () => {
      dialog.close();
      if (previous?.isConnected) previous.focus();
    };
  }, [modal]);
  if (!modal) return children;
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      className="fixed inset-0 m-auto max-h-[85vh] w-[calc(100%-2rem)] max-w-lg overflow-y-auto rounded-xl border border-border bg-surface p-6 text-foreground shadow-2xl backdrop:bg-black/65"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onCancel();
      }}
    >
      <h2 id={titleId} className="mb-4 text-lg font-semibold">
        {title}
      </h2>
      {children}
    </dialog>
  );
}

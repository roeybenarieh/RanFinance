import { useRef, useState } from "react";

import { api, messageFor } from "./api";
import ConfirmDialog from "./ConfirmDialog";

interface DeletePromptProps {
  title: string;
  message: string;
  confirmLabel: string;
  path: string;
  onDeleted: () => void;
  onCancel: () => void;
  fallbackFocus: () => HTMLElement | null;
}

export default function DeletePrompt(props: DeletePromptProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inFlight = useRef(false);
  const deleted = useRef(false);

  async function remove() {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      await api(props.path, { method: "DELETE" });
      deleted.current = true;
      props.onDeleted();
    } catch (failure) {
      setError(messageFor(failure));
      inFlight.current = false;
      setBusy(false);
    }
  }

  return (
    <ConfirmDialog
      title={props.title}
      message={props.message}
      confirmLabel={props.confirmLabel}
      cancelLabel="ביטול"
      busy={busy}
      error={error}
      destructive
      onConfirm={() => void remove()}
      onCancel={props.onCancel}
      onReturnFocus={() => props.fallbackFocus()?.focus()}
      returnFocusTo={() => (deleted.current ? props.fallbackFocus() : null)}
    />
  );
}

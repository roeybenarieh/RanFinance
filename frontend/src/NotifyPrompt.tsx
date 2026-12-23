import { useRef, useState } from "react";

import { api, messageFor } from "./api";
import ConfirmDialog from "./ConfirmDialog";

interface NotifyPromptProps {
  customerName: string;
  path: string;
  subject: string;
  onClose: (sent: boolean) => void;
  onReturnFocus?: () => void;
}

/** Asks the admin whether to email the customer, retrying safely on failure. */
export default function NotifyPrompt(props: NotifyPromptProps) {
  const key = useRef(crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function send() {
    setBusy(true);
    setError("");
    try {
      await api(props.path, { method: "POST", idempotencyKey: key.current });
      props.onClose(true);
    } catch (failure) {
      setError(`השינוי נשמר, אבל לא ניתן היה להוסיף את האימייל לתור השליחה. ${messageFor(failure)}`);
      setBusy(false);
    }
  }

  return (
    <ConfirmDialog
      title="לשלוח עדכון באימייל?"
      message={`${props.subject} לשלוח עדכון אל \u2068${props.customerName}\u2069?`}
      confirmLabel="שליחת אימייל"
      cancelLabel="לא לשלוח"
      busy={busy}
      error={error}
      onConfirm={() => void send()}
      onCancel={() => props.onClose(false)}
      onReturnFocus={props.onReturnFocus}
    />
  );
}

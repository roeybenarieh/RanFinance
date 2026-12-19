import { useRef, useState } from "react";

import { api, messageFor } from "./api";
import ConfirmDialog from "./ConfirmDialog";

interface NotifyPromptProps {
  customerName: string;
  path: string;
  subject: string;
  onClose: (sent: boolean) => void;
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
      setError(`Your change was saved, but the email was not queued. ${messageFor(failure)}`);
      setBusy(false);
    }
  }

  return (
    <ConfirmDialog
      title="Email the customer?"
      message={`${props.subject} Send ${props.customerName} an email about it?`}
      confirmLabel="Send email"
      cancelLabel="Don't send"
      busy={busy}
      error={error}
      onConfirm={() => void send()}
      onCancel={() => props.onClose(false)}
    />
  );
}

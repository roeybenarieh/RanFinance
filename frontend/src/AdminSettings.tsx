import { useState, type FormEvent } from "react";

import { api, messageFor } from "./api";
import { useLoad } from "./useLoad";

interface VerifyEmailProps {
  token: string;
  onConfirmed: () => void;
}

export function VerifyEmail({ token, onConfirmed }: VerifyEmailProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function confirm() {
    setBusy(true);
    setError("");
    try {
      await api("/admin/email-changes/confirm", { method: "POST", json: { token } });
      onConfirmed();
    } catch (failure) {
      setError(messageFor(failure));
      setBusy(false);
    }
  }

  return (
    <section className="panel narrow" aria-labelledby="verify-heading">
      <h2 id="verify-heading">Confirm your new email</h2>
      <p>Confirming changes your sign-in and notification address. You will sign in again.</p>
      <button type="button" className="primary" disabled={busy} onClick={() => void confirm()}>
        {busy ? "Confirming…" : "Confirm new email"}
      </button>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

export default function AdminSettings() {
  const settings = useLoad(() => api<{ notificationEmail: string }>("/admin/settings"), "settings");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await api("/admin/settings", {
        method: "PATCH",
        json: { notificationEmail: email, currentPassword: password },
      });
      setMessage("Check the new address for a confirmation link. Nothing changes until you confirm.");
      setPassword("");
    } catch (failure) {
      setError(messageFor(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="settings-heading">
      <h2 id="settings-heading">Account email</h2>
      <p>
        This address is used to sign in, reset your password, and receive notices when
        customers submit documents.
      </p>
      <p className="strong">{settings.data?.notificationEmail ?? "Loading…"}</p>
      <form onSubmit={(event) => void submit(event)}>
        <label htmlFor="new-email">New email</label>
        <input
          id="new-email"
          type="email"
          required
          maxLength={254}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <label htmlFor="current-password">Current password</label>
        <input
          id="current-password"
          type="password"
          autoComplete="current-password"
          required
          maxLength={256}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <button type="submit" className="primary" disabled={busy}>
          {busy ? "Sending…" : "Send confirmation link"}
        </button>
      </form>
      {message && <p role="status">{message}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

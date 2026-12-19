import { useState, type FormEvent } from "react";

import { api, messageFor } from "./api";

interface PasswordFormProps {
  heading: string;
  intro: string;
  endpoint: string;
  token: string;
  submitLabel: string;
  onDone: (message: string) => void;
}

/** Sets a password from a single-use emailed link (invitation or reset). */
export default function PasswordForm(props: PasswordFormProps) {
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (password !== confirmation) {
      setError("The passwords do not match.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api(props.endpoint, {
        method: "POST",
        json: { token: props.token, password },
      });
      props.onDone("Your password is set. Sign in to continue.");
    } catch (failure) {
      setError(messageFor(failure));
      setBusy(false);
    }
  }

  return (
    <section className="panel narrow" aria-labelledby="password-heading">
      <h2 id="password-heading">{props.heading}</h2>
      <p>{props.intro}</p>
      <form onSubmit={(event) => void submit(event)}>
        <label htmlFor="new-password">New password</label>
        <input
          id="new-password"
          type="password"
          autoComplete="new-password"
          required
          minLength={12}
          maxLength={256}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <p className="hint">Use at least 12 characters.</p>
        <label htmlFor="confirm-password">Confirm password</label>
        <input
          id="confirm-password"
          type="password"
          autoComplete="new-password"
          required
          minLength={12}
          maxLength={256}
          value={confirmation}
          onChange={(event) => setConfirmation(event.target.value)}
        />
        <button type="submit" className="primary" disabled={busy}>
          {busy ? "Saving…" : props.submitLabel}
        </button>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

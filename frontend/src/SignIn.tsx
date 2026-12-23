import { useState, type FormEvent } from "react";

import { api, ApiError, messageFor, readUser } from "./api";
import type { User } from "./types";

interface SignInProps {
  notice?: string;
  onSignedIn: (user: User) => void;
}

export default function SignIn({ notice, onSignedIn }: SignInProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [forgot, setForgot] = useState(false);
  const [resetSent, setResetSent] = useState(false);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = await api("/auth/login", { method: "POST", json: { email, password } });
      setPassword("");
      onSignedIn(readUser(data));
    } catch (failure) {
      setError(
        failure instanceof ApiError && failure.status === 401
          ? "כתובת האימייל או הסיסמה שגויות."
          : messageFor(failure),
      );
    } finally {
      setBusy(false);
    }
  }

  async function requestReset(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("/auth/password-resets", { method: "POST", json: { email } });
      setResetSent(true);
    } catch (failure) {
      setError(messageFor(failure));
    } finally {
      setBusy(false);
    }
  }

  if (forgot) {
    return (
      <section className="panel narrow" aria-labelledby="reset-heading">
        <p className="form-kicker">נחזור יחד לחשבון</p>
        <h2 id="reset-heading">איפוס סיסמה</h2>
        {resetSent ? (
          <p role="status">
            אם קיים חשבון המשויך לכתובת הזו, נשלח אליה קישור לאיפוס הסיסמה.
            הקישור תקף לשעה.
          </p>
        ) : (
          <form onSubmit={(event) => void requestReset(event)}>
            <p className="form-description">נשלח לך קישור לבחירת סיסמה חדשה.</p>
            <label htmlFor="reset-email">כתובת אימייל</label>
            <input
              id="reset-email"
              type="email"
              dir="ltr"
              autoComplete="username"
              required
              maxLength={254}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
            <button type="submit" className="primary" disabled={busy}>
              {busy ? "שולחים…" : "שליחת קישור לאיפוס"}
            </button>
          </form>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="button" className="link" onClick={() => setForgot(false)}>
          חזרה לכניסה
        </button>
      </section>
    );
  }

  return (
    <section className="panel narrow" aria-labelledby="signin-heading">
      <p className="form-kicker">נעים שחזרת</p>
      <h2 id="signin-heading">כניסה לחשבון</h2>
      <p className="form-description">המרחב האישי שלך מחכה לך כאן.</p>
      {notice && <p role="status">{notice}</p>}
      <form onSubmit={(event) => void signIn(event)}>
        <label htmlFor="email">כתובת אימייל</label>
        <input
          id="email"
          type="email"
          dir="ltr"
          autoComplete="username"
          required
          maxLength={254}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <label htmlFor="password">סיסמה</label>
        <input
          id="password"
          type="password"
          dir="ltr"
          autoComplete="current-password"
          required
          maxLength={256}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <button type="submit" className="primary" disabled={busy}>
          {busy ? "נכנסים…" : "כניסה לחשבון"}
        </button>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="button" className="link" onClick={() => setForgot(true)}>
        שכחת סיסמה?
      </button>
    </section>
  );
}

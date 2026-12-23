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
      <p className="form-kicker">כמעט סיימנו</p>
      <h2 id="verify-heading">אישור כתובת אימייל חדשה</h2>
      <p className="form-description">
        לאחר האישור, כתובת הכניסה וההתראות תשתנה ויהיה צורך להיכנס שוב.
      </p>
      <button type="button" className="primary" disabled={busy} onClick={() => void confirm()}>
        {busy ? "מאשרים…" : "אישור הכתובת החדשה"}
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
      setMessage("קישור לאישור נוסף לתור השליחה לכתובת החדשה. הכתובת תשתנה רק לאחר האישור.");
      setPassword("");
    } catch (failure) {
      setError(messageFor(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="settings-heading">
      <h2 id="settings-heading">הגדרות חשבון</h2>
      <p>
        הכתובת משמשת לכניסה, לאיפוס סיסמה ולקבלת עדכונים על מסמכים שהוגשו.
      </p>
      {settings.loading && !settings.data && <p role="status">טוענים…</p>}
      {settings.error ? (
        <div>
          <p className="error" role="alert">{messageFor(settings.error)}</p>
          <button type="button" className="secondary small" onClick={settings.reload}>
            ניסיון חוזר
          </button>
        </div>
      ) : null}
      {settings.data && <p className="strong"><bdi dir="ltr">{settings.data.notificationEmail}</bdi></p>}
      <form onSubmit={(event) => void submit(event)}>
        <label htmlFor="new-email">כתובת אימייל חדשה</label>
        <input
          id="new-email"
          type="email"
          dir="ltr"
          required
          maxLength={254}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <label htmlFor="current-password">הסיסמה הנוכחית</label>
        <input
          id="current-password"
          type="password"
          dir="ltr"
          autoComplete="current-password"
          required
          maxLength={256}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <button type="submit" className="primary" disabled={busy}>
          {busy ? "שולחים…" : "שליחת קישור לאישור"}
        </button>
      </form>
      {message && <p className="notice" role="status">{message}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

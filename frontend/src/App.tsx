import { useEffect, useState } from "react";

import AdminDashboard from "./AdminDashboard";
import AdminSettings, { VerifyEmail } from "./AdminSettings";
import { api, messageFor, readUser } from "./api";
import CustomerDocuments from "./CustomerDocuments";
import CustomerTasks from "./CustomerTasks";
import PasswordForm from "./PasswordForm";
import SignIn from "./SignIn";
import type { User } from "./types";

type LinkKind = "invite" | "reset" | "verifyEmail";
interface EmailLink {
  kind: LinkKind;
  token: string;
}

function readLink(): EmailLink | null {
  const params = new URLSearchParams(window.location.hash.slice(1));
  for (const kind of ["invite", "reset", "verifyEmail"] as const) {
    const token = params.get(kind);
    if (token) return { kind, token };
  }
  return null;
}

type Session = { state: "loading" } | { state: "error" } | { state: "ready"; user: User | null };

export default function App() {
  const [session, setSession] = useState<Session>({ state: "loading" });
  const [link, setLink] = useState<EmailLink | null>(readLink);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [showSettings, setShowSettings] = useState(false);

  useEffect(() => {
    function captureLink() {
      const next = readLink();
      if (next) setLink(next);
      // Keep one-time tokens out of the address bar and browser history.
      if (window.location.hash) {
        window.history.replaceState(null, "", window.location.pathname + window.location.search);
      }
    }
    captureLink();
    window.addEventListener("hashchange", captureLink);
    return () => window.removeEventListener("hashchange", captureLink);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    api("/auth/session")
      .then((data) => {
        if (controller.signal.aborted) return;
        const user =
          typeof data === "object" && data !== null && "user" in data && data.user === null
            ? null
            : readUser(data);
        setSession({ state: "ready", user });
      })
      .catch(() => {
        if (!controller.signal.aborted) setSession({ state: "error" });
      });
    return () => controller.abort();
  }, []);

  async function signOut() {
    setError("");
    try {
      await api("/auth/logout", { method: "POST" });
      setSession({ state: "ready", user: null });
      setShowSettings(false);
    } catch (failure) {
      setError(messageFor(failure));
    }
  }

  function finishLink(message: string) {
    setLink(null);
    setNotice(message);
    setSession({ state: "ready", user: null });
  }

  const user = session.state === "ready" ? session.user : null;
  let content;
  if (link?.kind === "invite") {
    content = (
      <PasswordForm
        heading="נעים להכיר"
        intro="כדי להפעיל את החשבון, יש לבחור סיסמה."
        endpoint="/auth/invitations/accept"
        token={link.token}
        submitLabel="הפעלת החשבון"
        onDone={finishLink}
      />
    );
  } else if (link?.kind === "reset") {
    content = (
      <PasswordForm
        heading="בחירת סיסמה חדשה"
        intro="אפשר להשתמש בקישור פעם אחת, והוא תקף לשעה מרגע שליחתו."
        endpoint="/auth/password-resets/confirm"
        token={link.token}
        submitLabel="עדכון הסיסמה"
        onDone={finishLink}
      />
    );
  } else if (session.state === "loading") {
    content = <p role="status">טוענים את המרחב האישי…</p>;
  } else if (session.state === "error") {
    content = (
      <p className="error" role="alert">
        המרחב האישי אינו זמין כרגע. כדאי לנסות שוב בעוד כמה דקות.
      </p>
    );
  } else if (!user) {
    content = (
      <SignIn
        notice={
          notice ||
          (link?.kind === "verifyEmail"
            ? "יש להיכנס כמנהל או מנהלת כדי לאשר את כתובת האימייל החדשה."
            : undefined)
        }
        onSignedIn={(signedIn) => {
          setNotice("");
          setSession({ state: "ready", user: signedIn });
        }}
      />
    );
  } else if (link?.kind === "verifyEmail" && user.role === "ADMIN") {
    content = (
      <VerifyEmail
        token={link.token}
        onConfirmed={() => finishLink("כתובת האימייל עודכנה. אפשר להיכנס עם הכתובת החדשה.")}
      />
    );
  } else if (user.role === "ADMIN") {
    content = showSettings ? <AdminSettings /> : <AdminDashboard />;
  } else {
    content = (
      <div>
        <div className="page-intro">
          <p className="page-eyebrow">המרחב האישי שלך</p>
          <h2 className="page-title">טוב לראות אותך כאן</h2>
          <p>כל המסמכים והמשימות שלך, במקום אחד.</p>
        </div>
        <CustomerDocuments customerId={user.id} />
        <CustomerTasks customerId={user.id} />
      </div>
    );
  }

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          <div>
            <h1 lang="en" dir="ltr">YourFinTec</h1>
            <p>המרחב האישי שלך</p>
          </div>
        </div>
        {user && (
          <nav aria-label="החשבון שלי">
            <bdi className="account-email" dir="ltr">{user.email}</bdi>
            {user.role === "ADMIN" && (
              <button
                type="button"
                className="secondary small"
                onClick={() => setShowSettings(!showSettings)}
              >
                {showSettings ? "כל הלקוחות" : "הגדרות חשבון"}
              </button>
            )}
            <button type="button" className="secondary small" onClick={() => void signOut()}>
              יציאה
            </button>
          </nav>
        )}
      </header>
      <main className={user ? "main-content" : "main-content guest-content"}>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {user ? (
          content
        ) : (
          <div className="guest-layout">
            <div className="welcome-panel">
              <span className="welcome-rule" aria-hidden="true" />
              <p className="welcome-label">טוב שיש מקום שמרכז הכול</p>
              <h2>הכסף שלך.<br />הדרך שלך.<br /><span>הליווי שלנו.</span></h2>
              <p className="welcome-description">
                המסמכים, המשימות והצעדים הבאים שלך נפגשים כאן, במרחב אחד פשוט ונוח.
              </p>
              <div className="welcome-topics" aria-hidden="true">
                <span>מסמכים</span>
                <span>משימות</span>
                <span>ליווי אישי</span>
              </div>
            </div>
            <div className="guest-form">{content}</div>
          </div>
        )}
      </main>
      <footer className="site-footer">
        <span>הכסף שלך. הדרך שלך. הליווי שלנו.</span>
        <span lang="en" dir="ltr">YourFinTec</span>
      </footer>
    </div>
  );
}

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
        heading="Welcome"
        intro="Choose a password to activate your account."
        endpoint="/auth/invitations/accept"
        token={link.token}
        submitLabel="Activate account"
        onDone={finishLink}
      />
    );
  } else if (link?.kind === "reset") {
    content = (
      <PasswordForm
        heading="Choose a new password"
        intro="This link works once and expires an hour after it was sent."
        endpoint="/auth/password-resets/confirm"
        token={link.token}
        submitLabel="Update password"
        onDone={finishLink}
      />
    );
  } else if (session.state === "loading") {
    content = <p role="status">Loading…</p>;
  } else if (session.state === "error") {
    content = (
      <p className="error" role="alert">
        The portal is unavailable right now. Please try again later.
      </p>
    );
  } else if (!user) {
    content = (
      <SignIn
        notice={
          notice ||
          (link?.kind === "verifyEmail"
            ? "Sign in as the administrator to confirm your new email."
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
        onConfirmed={() => finishLink("Your email was updated. Sign in with the new address.")}
      />
    );
  } else if (user.role === "ADMIN") {
    content = showSettings ? <AdminSettings /> : <AdminDashboard />;
  } else {
    content = (
      <div>
        <h2 className="page-title">Welcome</h2>
        <CustomerDocuments customerId={user.id} />
        <CustomerTasks customerId={user.id} />
      </div>
    );
  }

  return (
    <div className="shell">
      <header className="topbar">
        <h1>Customer portal</h1>
        {user && (
          <nav aria-label="Account">
            <span className="muted">{user.email}</span>
            {user.role === "ADMIN" && (
              <button
                type="button"
                className="secondary small"
                onClick={() => setShowSettings(!showSettings)}
              >
                {showSettings ? "Customers" : "Account email"}
              </button>
            )}
            <button type="button" className="secondary small" onClick={() => void signOut()}>
              Sign out
            </button>
          </nav>
        )}
      </header>
      <main>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {content}
      </main>
    </div>
  );
}

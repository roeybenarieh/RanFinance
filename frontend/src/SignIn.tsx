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
          ? "Invalid email or password."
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
        <h2 id="reset-heading">Reset your password</h2>
        {resetSent ? (
          <p role="status">
            If an account exists for that email, a reset link has been sent. The link expires
            in one hour.
          </p>
        ) : (
          <form onSubmit={(event) => void requestReset(event)}>
            <label htmlFor="reset-email">Email</label>
            <input
              id="reset-email"
              type="email"
              autoComplete="username"
              required
              maxLength={254}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
            <button type="submit" className="primary" disabled={busy}>
              {busy ? "Sending…" : "Send reset link"}
            </button>
          </form>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="button" className="link" onClick={() => setForgot(false)}>
          Back to sign in
        </button>
      </section>
    );
  }

  return (
    <section className="panel narrow" aria-labelledby="signin-heading">
      <h2 id="signin-heading">Sign in</h2>
      {notice && <p role="status">{notice}</p>}
      <form onSubmit={(event) => void signIn(event)}>
        <label htmlFor="email">Email</label>
        <input
          id="email"
          type="email"
          autoComplete="username"
          required
          maxLength={254}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <label htmlFor="password">Password</label>
        <input
          id="password"
          type="password"
          autoComplete="current-password"
          required
          maxLength={256}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <button type="submit" className="primary" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="button" className="link" onClick={() => setForgot(true)}>
        Forgot your password?
      </button>
    </section>
  );
}

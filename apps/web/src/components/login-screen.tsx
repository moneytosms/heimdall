"use client";

import { ArrowRight, LockKeyhole } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";

type SignInState = "checking" | "ready" | "not_configured" | "unavailable";

export function LoginScreen({
  state,
  onAuthenticated,
  onRetry,
}: {
  state: SignInState;
  onAuthenticated: () => void;
  onRetry: () => void;
}) {
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const response = await fetch("/api/session", {
        method: "POST",
        credentials: "same-origin",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ secret }),
      });
      const result = (await response.json()) as {
        error?: { message?: string };
      };
      if (!response.ok) {
        setError(result.error?.message ?? "Sign-in failed. Try again.");
        return;
      }
      setSecret("");
      onAuthenticated();
    } catch {
      setError("The sign-in service could not be reached.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login-screen">
      <section className="login-card" aria-labelledby="login-heading">
        <Link className="brand login-brand" href="/">
          <span className="brand-mark" aria-hidden="true">
            H
          </span>
          <span className="brand-copy">
            <strong>Heimdall</strong>
            <small>Experiment. Govern. Release.</small>
          </span>
        </Link>
        <div className="login-rule" />
        <div className="login-icon">
          <LockKeyhole size={18} aria-hidden="true" />
        </div>
        <div className="eyebrow page-eyebrow">OPERATOR ACCESS</div>
        <h1 id="login-heading">Sign in to your control plane</h1>
        <p className="login-description">
          Use the operator secret configured for this self-hosted instance.
        </p>

        {state === "checking" && (
          <div className="quiet-copy" role="status">
            Checking local sign-in configuration…
          </div>
        )}
        {state === "not_configured" && (
          <div className="login-alert" role="alert">
            <strong>Operator sign-in is not configured.</strong>
            <span>
              Set the operator secret, session secret, and server-side API
              bearer token, then reload this page.
            </span>
            <button
              className="button button-secondary button-small"
              type="button"
              onClick={onRetry}
            >
              Check again
            </button>
          </div>
        )}
        {state === "unavailable" && (
          <div className="login-alert" role="alert">
            <strong>Sign-in configuration could not be checked.</strong>
            <span>Retry after the web server is ready.</span>
            <button
              className="button button-secondary button-small"
              type="button"
              onClick={onRetry}
            >
              Retry
            </button>
          </div>
        )}
        {state === "ready" && (
          <form className="login-form" onSubmit={signIn}>
            <label className="field-label" htmlFor="operator-secret">
              Operator secret
              <input
                id="operator-secret"
                className="text-input"
                type="password"
                name="operator-secret"
                autoComplete="current-password"
                required
                value={secret}
                onChange={(event) => setSecret(event.target.value)}
              />
            </label>
            {error && (
              <div className="form-error" role="alert">
                {error}
              </div>
            )}
            <button
              className="button button-primary login-submit"
              type="submit"
              disabled={busy || secret.length === 0}
            >
              {busy ? "Signing in…" : "Continue"}
              {!busy && <ArrowRight size={16} aria-hidden="true" />}
            </button>
          </form>
        )}
        <div className="login-footer">
          <span>
            Credentials are verified by this server. The browser never receives
            the backend operator token.
          </span>
          <Link href="/?preview=fixtures">Open fixture preview</Link>
        </div>
      </section>
    </main>
  );
}

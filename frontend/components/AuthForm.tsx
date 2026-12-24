"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "./AuthProvider";

/** Only follow ?next= to pages on this site, never to another domain. */
function safeNext(next: string | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

export default function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const { login, signup } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // Fields and button stay locked until React has loaded, so nothing typed
  // or clicked in the first instant is lost or sent as a plain HTML form.
  const [ready, setReady] = useState(false);
  useEffect(() => setReady(true), []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (mode === "login") await login(email, password);
      else await signup(email, password, name);
      router.push(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const other = mode === "login" ? "signup" : "login";
  const otherHref = `/${other}${next !== "/" ? `?next=${encodeURIComponent(next)}` : ""}`;

  return (
    <div className="page auth">
      <form className="auth-card" method="post" onSubmit={submit}>
        <h1>{mode === "login" ? "Welcome back" : "Make an account"}</h1>
        <fieldset className="auth-fields" disabled={!ready}>
        {mode === "signup" && (
          <label>
            Name <span className="muted">(optional)</span>
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={40} autoComplete="nickname" />
          </label>
        )}
        <label>
          Email
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        </label>
        <label>
          Password
          <input
            type="password"
            required
            minLength={mode === "signup" ? 8 : 1}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete={mode === "login" ? "current-password" : "new-password"}
          />
        </label>
        {mode === "signup" && <p className="hint">At least 8 characters.</p>}
        </fieldset>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="btn wide" disabled={busy || !ready}>
          {busy ? "One moment..." : mode === "login" ? "Log in" : "Sign up"}
        </button>
        <p className="muted switch">
          {mode === "login" ? "New here? " : "Already have an account? "}
          <Link href={otherHref}>{mode === "login" ? "Make an account" : "Log in"}</Link>
        </p>
      </form>
    </div>
  );
}

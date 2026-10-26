"use client";
import { useEffect, useState, type FormEvent } from "react";
import { BookOpen, Eye, EyeOff, LoaderCircle } from "lucide-react";
import { authModel } from "@/models/auth";
import { setCsrfToken } from "@/lib/http";
import { vi } from "@/content/vi";
function returnUrl() {
  try {
    const target = new URL(
      new URLSearchParams(window.location.search).get("next") || "/",
      window.location.origin,
    );
    return target.origin === window.location.origin &&
      target.pathname !== "/login"
      ? target.pathname + target.search
      : "/";
  } catch {
    return "/";
  }
}
export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    authModel
      .me()
      .then(() => window.location.replace(returnUrl()))
      .catch(() => {});
  }, []);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const session = await authModel.login(email.trim(), password);
      setCsrfToken(session.csrf_token);
      window.location.replace(returnUrl());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : vi.ui.sessionError);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="auth-page">
      <div className="auth-layout">
        <a className="brand" href="/" aria-label="LectureFlow">
          <span className="brand-icon">
            <BookOpen size={24} />
          </span>
          {vi.common.brandName}
          <span>{vi.common.brandSuffix}</span>
        </a>
        <form className="panel auth-form" onSubmit={submit}>
          <div>
            <h1>{vi.ui.loginTitle}</h1>
            <p>{vi.ui.loginHint}</p>
          </div>
          <label className="field">
            {vi.ui.email}
            <input
              type="email"
              autoComplete="username"
              required
              maxLength={254}
              disabled={busy}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </label>
          <label className="field" htmlFor="login-password">
            {vi.ui.password}
          </label>
          <div className="password-field">
            <input
              id="login-password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              required
              maxLength={256}
              disabled={busy}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
            <button
              type="button"
              className="icon-button"
              aria-label={
                showPassword ? vi.ui.hidePassword : vi.ui.showPassword
              }
              aria-pressed={showPassword}
              onClick={() => setShowPassword((value) => !value)}
            >
              {showPassword ? <EyeOff size={19} /> : <Eye size={19} />}
            </button>
          </div>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button className="primary full" type="submit" disabled={busy}>
            {busy && <LoaderCircle size={17} className="spin" />}
            {busy ? vi.ui.loggingIn : vi.ui.login}
          </button>
          <p className="account-help">{vi.ui.accountHelp}</p>
        </form>
      </div>
    </main>
  );
}

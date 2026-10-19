"use client";
import { useEffect, useState, type FormEvent } from "react";
import { authModel } from "@/models/auth";
import { setCsrfToken } from "@/lib/http";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    authModel.me().then(() => window.location.replace("/")).catch(() => {});
  }, []);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const session = await authModel.login(email, password);
      setCsrfToken(session.csrf_token);
      window.location.replace("/");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Đăng nhập thất bại.");
    } finally { setBusy(false); }
  }
  return <main className="auth-page"><form className="panel auth-form" onSubmit={submit}>
    <h1>Đăng nhập LectureFlow</h1>
    <label>Email<input type="email" autoComplete="username" required value={email} onChange={e => setEmail(e.target.value)} /></label>
    <label>Mật khẩu<input type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} /></label>
    {error && <p className="error" role="alert">{error}</p>}
    <button className="primary" type="submit" disabled={busy}>{busy ? "Đang đăng nhập…" : "Đăng nhập"}</button>
  </form></main>;
}

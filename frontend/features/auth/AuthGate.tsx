"use client";
import { useEffect, useState } from "react";
import { authModel, type AuthUser } from "@/models/auth";
import { setCsrfToken } from "@/lib/http";
import WorkspaceScreen from "@/features/workspace/WorkspaceScreen";
import { setRecordingIdentity } from "@/models/recordings";
import { vi } from "@/content/vi";
import { LoaderCircle } from "lucide-react";

export function AuthGate({ page }: { page: "workspace" | "portal" }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    setError("");
    let active = true;
    const unauthorized = () => {
      setCsrfToken("");
      setRecordingIdentity(null);
      window.location.assign(
        `/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`,
      );
    };
    window.addEventListener("lectureflow:unauthorized", unauthorized);
    authModel
      .me()
      .then((session) => {
        if (!active) return;
        setCsrfToken(session.csrf_token);
        setRecordingIdentity(session.user);
        setUser(session.user);
      })
      .catch((reason: { status?: number }) => {
        if (!active) return;
        if (reason.status === 401) unauthorized();
        else setError(vi.ui.sessionError);
      });
    return () => {
      active = false;
      window.removeEventListener("lectureflow:unauthorized", unauthorized);
    };
  }, [attempt]);
  if (error)
    return (
      <main className="auth-page">
        <div className="panel empty">
          <p className="error" role="alert">
            {error}
          </p>
          <button onClick={() => setAttempt((value) => value + 1)}>
            {vi.ui.retry}
          </button>
        </div>
      </main>
    );
  if (!user)
    return (
      <main className="auth-page">
        <div className="empty" role="status">
          <LoaderCircle className="spin" />
          <p>{vi.ui.checkingSession}</p>
        </div>
      </main>
    );
  return <WorkspaceScreen user={user} />;
}

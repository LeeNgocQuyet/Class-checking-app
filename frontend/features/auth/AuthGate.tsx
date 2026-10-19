"use client";
import { useEffect, useState } from "react";
import { authModel, type AuthUser } from "@/models/auth";
import { setCsrfToken } from "@/lib/http";
import WorkspaceScreen from "@/features/workspace/WorkspaceScreen";
import PortalScreen from "@/features/portal/PortalScreen";
import { setRecordingIdentity } from "@/models/recordings";

export function AuthGate({ page }: { page: "workspace" | "portal" }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    const unauthorized = () => { setCsrfToken(""); setRecordingIdentity(null); window.location.assign("/login"); };
    window.addEventListener("lectureflow:unauthorized", unauthorized);
    authModel.me().then((session) => {
      if (!active) return;
      setCsrfToken(session.csrf_token);
      setRecordingIdentity(session.user);
      setUser(session.user);
    }).catch((reason: { status?: number }) => {
      if (!active) return;
      if (reason.status === 401) unauthorized();
      else setError("Không kết nối được máy chủ. Hãy tải lại trang.");
    });
    return () => { active = false; window.removeEventListener("lectureflow:unauthorized", unauthorized); };
  }, []);
  if (error) return <main className="auth-page"><p className="error">{error}</p></main>;
  if (!user) return <main className="auth-page"><p>Đang kiểm tra phiên đăng nhập…</p></main>;
  return page === "workspace" ? <WorkspaceScreen user={user} /> : <PortalScreen />;
}

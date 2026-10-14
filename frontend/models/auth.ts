import { api } from "@/lib/http";

export type AuthUser = { id: string; email: string; role: "user" | "admin" };
export type AuthSession = { user: AuthUser; csrf_token: string };

export const authModel = {
  me: () => api<AuthSession>("/auth/me"),
  login: (email: string, password: string) => api<AuthSession>("/auth/login", {
    method: "POST", body: JSON.stringify({ email, password }),
  }),
  logout: () => api<{ ok: boolean }>("/auth/logout", { method: "POST" }),
};

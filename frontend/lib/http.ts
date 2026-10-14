import { vi } from "@/content/vi";
let csrfToken = "";
export function setCsrfToken(value: string) { csrfToken = value; }
export class ApiError extends Error {
  constructor(message: string, public status: number, public code?: string) {
    super(message);
  }
}
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    credentials: "same-origin",
    headers: {
      ...(init?.body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...init?.headers,
      ...(init?.method && !["GET", "HEAD"].includes(init.method.toUpperCase()) && csrfToken && path !== "/auth/login"
        ? { "X-CSRF-Token": csrfToken } : {}),
    },
  });
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/auth/") && typeof window !== "undefined") {
      window.dispatchEvent(new Event("lectureflow:unauthorized"));
    }
    const data = await response.json().catch(() => ({}));
    throw new ApiError(
      typeof data.error?.message === "string"
        ? data.error.message
        : typeof data.detail === "string"
        ? data.detail
        : response.status === 422
          ? vi.api.validationError
          : vi.api.connectionError(response.status),
      response.status,
      data.error?.code,
    );
  }
  return response.json();
}

import { vi } from "@/content/vi";
export class ApiError extends Error {
  constructor(message: string, public status: number, public code?: string) {
    super(message);
  }
}
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...init?.headers,
    },
  });
  if (!response.ok) {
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

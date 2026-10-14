import { afterEach, expect, it, vi } from "vitest";
import { authModel } from "@/models/auth";
import { lectureModel } from "@/models/api";
import { setCsrfToken } from "@/lib/http";

afterEach(() => { vi.unstubAllGlobals(); setCsrfToken(""); });

it("sends the session CSRF token on writes but not on login", async () => {
  const fetch = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({
      user: { id: "u1", email: "user@example.test", role: "user" },
      csrf_token: "csrf-from-server",
    }), { status: 200 }))
    .mockResolvedValueOnce(new Response(JSON.stringify({ id: "lecture-1" }), { status: 202 }));
  vi.stubGlobal("fetch", fetch);
  const session = await authModel.login("user@example.test", "a-password");
  setCsrfToken(session.csrf_token);
  await lectureModel.createDemo("HTTP", "Web");
  expect(fetch.mock.calls[0][1].headers["X-CSRF-Token"]).toBeUndefined();
  expect(fetch.mock.calls[1][1].headers["X-CSRF-Token"]).toBe("csrf-from-server");
  expect(fetch.mock.calls[1][1].credentials).toBe("same-origin");
});

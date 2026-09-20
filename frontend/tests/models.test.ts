import { afterEach, describe, it, expect, vi } from "vitest";
import { lectureModel, quizModel } from "@/models/api";
afterEach(() => vi.unstubAllGlobals());
describe("Model API contract", () => {
  it("prefers structured AI errors while keeping legacy detail support", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      detail: "Legacy error", error: { message: "AI quota exhausted" },
    }), { status: 429 })));
    await expect(lectureModel.health()).rejects.toThrow("AI quota exhausted");
  });
  it("sends the revision on publication and exposes backend errors", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue({
        ok: false,
        status: 409,
        json: async () => ({ detail: "Revision mismatch" }),
      });
    vi.stubGlobal("fetch", fetch);
    await expect(quizModel.transition("q-1", 7, "publish")).rejects.toThrow(
      "Revision mismatch",
    );
    expect(fetch).toHaveBeenCalledWith(
      "/api/quizzes/q-1/publish",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ revision: 7 }),
      }),
    );
  });
  it("uploads actual media with multipart content and filename fallback", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({ id: "l-1" }) });
    vi.stubGlobal("fetch", fetch);
    const media = new File(["recorded content"], "lecture.webm", {
      type: "audio/webm",
    });
    await lectureModel.upload({
      media,
      title: "  ",
      course: "Web",
      source: "meeting",
    });
    const [url, request] = fetch.mock.calls[0];
    expect(url).toBe("/api/lectures/upload");
    expect(request.body.get("file").size).toBe(media.size);
    expect(request.body.get("title")).toBe("lecture");
    expect(request.body.get("source")).toBe("meeting");
    expect(request.headers).not.toHaveProperty("Content-Type");
  });
});

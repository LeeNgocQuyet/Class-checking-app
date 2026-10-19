import { File as NodeFile } from "node:buffer";
import { webcrypto } from "node:crypto";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { lectureModel } from "@/models/api";

const part = 1024 * 1024;
function input(content: Uint8Array | string = "real audio bytes") {
  return {
    media: new NodeFile([content], "lecture.webm") as unknown as File,
    title: " ",
    course: "Web",
    source: "meeting" as const,
  };
}
const response = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status });
beforeEach(() => {
  vi.stubGlobal("crypto", webcrypto);
  localStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("sends real bytes and resumes only missing parts after a fresh invocation", async () => {
  const data = input(new Uint8Array(part + 3).fill(7));
  const onTransfer = vi.fn();
  const fetch = vi.fn().mockImplementation(async (url: string) => {
    if (url === "/api/uploads")
      return response({ id: "u1", received: [0], chunk_size: part });
    if (url.endsWith("/complete")) return response({ id: "l1" });
    return response({});
  });
  vi.stubGlobal("fetch", fetch);
  expect(await lectureModel.upload({ ...data, onTransfer })).toEqual({
    id: "l1",
  });
  expect(onTransfer.mock.calls).toEqual([
    [part, part + 3],
    [part + 3, part + 3],
  ]);
  const manifest = JSON.parse(fetch.mock.calls[0][1].body);
  expect(manifest).toMatchObject({
    title: "lecture",
    source: "meeting",
    size: part + 3,
  });
  expect(manifest.hashes).toHaveLength(2);
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    "/api/uploads",
    "/api/uploads/u1/chunks/1",
    "/api/uploads/u1/complete",
  ]);
  const body = fetch.mock.calls[1][1].body;
  expect(new Uint8Array(await body.arrayBuffer())).toEqual(
    new Uint8Array([7, 7, 7]),
  );
  const firstKey = fetch.mock.calls[0][1].headers["Idempotency-Key"];
  await lectureModel.upload(data);
  expect(fetch.mock.calls[3][1].headers["Idempotency-Key"]).toBe(firstKey);
});

it("recovers a lost completion response using the same session", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(
      response({ id: "u2", chunk_size: part, received: [0] }),
    )
    .mockRejectedValueOnce(new TypeError("network lost"))
    .mockResolvedValueOnce(response({ id: "existing" }));
  vi.stubGlobal("fetch", fetch);
  expect(await lectureModel.upload(input())).toEqual({ id: "existing" });
  expect(fetch.mock.calls.slice(1).map(([url]) => url)).toEqual([
    "/api/uploads/u2/complete",
    "/api/uploads/u2/complete",
  ]);
});

it("does not retry validation errors or submit completion after a rejected chunk", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(
      response({ id: "u3", chunk_size: part, received: [] }),
    )
    .mockResolvedValueOnce(response({ detail: "checksum mismatch" }, 409));
  vi.stubGlobal("fetch", fetch);
  await expect(lectureModel.upload(input())).rejects.toThrow(
    "checksum mismatch",
  );
  expect(fetch).toHaveBeenCalledTimes(2);
});

it("renews expired sessions but never renews a completed session", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(response({ detail: "expired" }, 410))
    .mockResolvedValueOnce(
      response({
        id: "new",
        chunk_size: part,
        received: [0],
        status: "COMPLETED",
      }),
    )
    .mockResolvedValueOnce(response({ id: "existing" }));
  vi.stubGlobal("fetch", fetch);
  expect(await lectureModel.upload(input("expired-session-content"))).toEqual({
    id: "existing",
  });
  expect(fetch.mock.calls[0][1].headers["Idempotency-Key"]).not.toBe(
    fetch.mock.calls[1][1].headers["Idempotency-Key"],
  );
});

it("uses content identity rather than file name and size", async () => {
  const fetch = vi
    .fn()
    .mockImplementation(async (url: string) =>
      url === "/api/uploads"
        ? response({ id: "u4", chunk_size: part, received: [0] })
        : response({ id: "l4" }),
    );
  vi.stubGlobal("fetch", fetch);
  await lectureModel.upload(input("aaa"));
  await lectureModel.upload(input("bbb"));
  expect(fetch.mock.calls[0][1].headers["Idempotency-Key"]).not.toBe(
    fetch.mock.calls[2][1].headers["Idempotency-Key"],
  );
});

it("stops before sending another part when paused", async () => {
  const controller = new AbortController();
  const fetch = vi.fn().mockImplementation(async () => {
    controller.abort();
    return response({ id: "u5", chunk_size: part, received: [] });
  });
  vi.stubGlobal("fetch", fetch);
  await expect(
    lectureModel.upload({ ...input(), signal: controller.signal }),
  ).rejects.toThrow();
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("bounds network retries and resumes the acknowledged part on the next attempt", async () => {
  const data = input("bounded-retry-content");
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(
      response({ id: "u6", chunk_size: part, received: [] }),
    )
    .mockRejectedValueOnce(new TypeError("response lost"))
    .mockRejectedValueOnce(new TypeError("offline"))
    .mockRejectedValueOnce(new TypeError("offline"));
  vi.stubGlobal("fetch", fetch);
  await expect(lectureModel.upload(data)).rejects.toThrow(
    "Kết nối bị gián đoạn",
  );
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    "/api/uploads",
    "/api/uploads/u6/chunks/0",
    "/api/uploads/u6/chunks/0",
    "/api/uploads/u6/chunks/0",
  ]);
  fetch
    .mockResolvedValueOnce(
      response({ id: "u6", chunk_size: part, received: [0] }),
    )
    .mockResolvedValueOnce(response({ id: "l6" }));
  expect(await lectureModel.upload(data)).toEqual({ id: "l6" });
  expect(fetch.mock.calls.slice(4).map(([url]) => url)).toEqual([
    "/api/uploads",
    "/api/uploads/u6/complete",
  ]);
});

import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  acquireRecordingLock,
  recordingStore,
  recoverRecording,
  RECORDING_DB,
  withRecordingLock,
  setRecordingIdentity,
} from "@/models/recordings";
import { installRecordingBrowser } from "./recording-test-support";
import { IDBObjectStore } from "fake-indexeddb";

beforeEach(() => installRecordingBrowser());
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
const create = (id = "r1") =>
  recordingStore.create({
    id,
    title: "Original title",
    course: "Web",
    filename: `meet-${id}.webm`,
    mime: "audio/webm",
  });

it("reopens persisted chunks in order with unchanged file identity and metadata", async () => {
  const original = await create();
  await recordingStore.append(original.id, 0, new Blob(["first"]));
  await recordingStore.append(original.id, 1, new Blob(["second"]));
  const recovered = await recoverRecording(original.id);
  expect(await recovered.file.text()).toBe("firstsecond");
  expect(recovered.file.name).toBe(original.filename);
  expect(recovered.file.lastModified).toBe(original.createdAt);
  expect(recovered.draft).toMatchObject({
    state: "interrupted",
    bytes: 11,
    chunkCount: 2,
    title: "Original title",
    course: "Web",
  });
  expect((await recordingStore.list())[0]).toEqual(recovered.draft);
});

it("rejects missing, repeated or out-of-order chunks without changing counters", async () => {
  await create();
  await expect(
    recordingStore.append("r1", 1, new Blob(["later"])),
  ).rejects.toThrow();
  expect((await recordingStore.list())[0].chunkCount).toBe(0);
  await recordingStore.append("r1", 0, new Blob(["first"]));
  await expect(
    recordingStore.append("r1", 0, new Blob(["again"])),
  ).rejects.toThrow();
  expect((await recordingStore.read("r1")).draft.bytes).toBe(5);
  await recordingStore.finish("r1", "ready");
  await expect(
    recordingStore.append("r1", 1, new Blob(["after-stop"])),
  ).rejects.toThrow();
});

it("never recovers or deletes a recording owned by a live tab", async () => {
  await create();
  await recordingStore.append("r1", 0, new Blob(["audio"]));
  const release = await acquireRecordingLock("r1");
  await expect(recoverRecording("r1")).rejects.toThrow("tab khác");
  await expect(
    withRecordingLock("r1", () => recordingStore.remove("r1")),
  ).rejects.toThrow("tab khác");
  expect((await recordingStore.list())[0].state).toBe("recording");
  release();
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect((await recoverRecording("r1")).draft.state).toBe("interrupted");
});

it("keeps the original after upload and explicitly deletes only the selected recording", async () => {
  await create("r1");
  await create("r2");
  await recordingStore.append("r1", 0, new Blob(["one"]));
  await recordingStore.append("r2", 0, new Blob(["two"]));
  await recordingStore.finish("r1", "ready");
  await recordingStore.markUploaded("r1", "lecture-1");
  const saved = await recoverRecording("r1");
  expect(saved.draft).toMatchObject({
    uploadedLectureId: "lecture-1",
    state: "ready",
  });
  expect(await saved.file.text()).toBe("one");
  await withRecordingLock("r1", () => recordingStore.remove("r1"));
  expect((await recordingStore.list()).map((row) => row.id)).toEqual(["r2"]);
  await expect(recordingStore.read("r1")).rejects.toThrow();
  expect(await (await recordingStore.read("r2")).file.text()).toBe("two");
});

it("keeps browser recordings separate when accounts switch", async () => {
  await create("owner-a");
  await recordingStore.append("owner-a", 0, new Blob(["private audio"]));
  setRecordingIdentity({ id: "another-user", role: "user" });
  expect(await recordingStore.list()).toEqual([]);
  await expect(recordingStore.read("owner-a")).rejects.toThrow();
  await expect(recordingStore.remove("owner-a")).rejects.toThrow();
  setRecordingIdentity({ id: "test-user", role: "user" });
  expect(await (await recordingStore.read("owner-a")).file.text()).toBe(
    "private audio",
  );
});

it("shows pre-login recordings only to the administrator", async () => {
  const draft = await create("legacy");
  await new Promise<void>((resolve, reject) => {
    const request = indexedDB.open(RECORDING_DB, 1);
    request.onsuccess = () => {
      const db = request.result;
      const tx = db.transaction("recordings", "readwrite");
      tx.objectStore("recordings").put({ ...draft, ownerId: undefined });
      tx.oncomplete = () => {
        db.close();
        resolve();
      };
      tx.onabort = () => {
        db.close();
        reject(tx.error);
      };
    };
  });
  expect(await recordingStore.list()).toEqual([]);
  setRecordingIdentity({ id: "admin", role: "admin" });
  expect((await recordingStore.list()).map((row) => row.id)).toEqual([
    "legacy",
  ]);
});

it("rejects a corrupted missing chunk instead of silently producing truncated audio", async () => {
  await create();
  await recordingStore.append("r1", 0, new Blob(["audio"]));
  await new Promise<void>((resolve, reject) => {
    const request = indexedDB.open(RECORDING_DB, 1);
    request.onsuccess = () => {
      const db = request.result;
      const tx = db.transaction("chunks", "readwrite");
      tx.objectStore("chunks").delete(["r1", 0]);
      tx.oncomplete = () => {
        db.close();
        resolve();
      };
      tx.onabort = () => {
        db.close();
        reject(tx.error);
      };
    };
  });
  await expect(recordingStore.read("r1")).rejects.toThrow("không đầy đủ");
});

it("reports unsupported storage instead of claiming the recording was saved", async () => {
  vi.stubGlobal("indexedDB", undefined);
  await expect(create()).rejects.toThrow("chưa hỗ trợ");
});

it("rolls back both chunk and byte count if the storage transaction aborts", async () => {
  await create();
  const put = IDBObjectStore.prototype.put;
  const spy = vi
    .spyOn(IDBObjectStore.prototype, "put")
    .mockImplementation(function (this: IDBObjectStore, value, key) {
      const request = put.call(this, value, key);
      if (this.name === "recordings" && value.chunkCount === 1)
        this.transaction.abort();
      return request;
    });
  await expect(
    recordingStore.append("r1", 0, new Blob(["audio"])),
  ).rejects.toThrow();
  expect((await recordingStore.list())[0]).toMatchObject({
    bytes: 0,
    chunkCount: 0,
  });
  spy.mockRestore();
  // If the chunk survived, adding index 0 again would violate its primary key.
  await recordingStore.append("r1", 0, new Blob(["audio"]));
  expect(await (await recordingStore.read("r1")).file.text()).toBe("audio");
});

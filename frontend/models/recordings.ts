import { vi } from "@/content/vi";

export type RecordingDraft = {
  id: string;
  ownerId?: string;
  title: string;
  course: string;
  filename: string;
  mime: string;
  createdAt: number;
  updatedAt: number;
  state: "recording" | "ready" | "interrupted";
  bytes: number;
  chunkCount: number;
  uploadedLectureId?: string;
};
type StoredChunk = { recordingId: string; index: number; blob: Blob };
export const RECORDING_DB = "lectureflow-recordings-v1";
export const MAX_RECORDING_BYTES = 250 * 1024 * 1024;
type RecordingIdentity = { id: string; role: "user" | "admin" };
let identity: RecordingIdentity | null = null;
export function setRecordingIdentity(value: RecordingIdentity | null) { identity = value; }
function canAccess(draft: RecordingDraft) {
  return !!identity && (draft.ownerId === identity.id || (!draft.ownerId && identity.role === "admin"));
}
function requireAccess(draft: RecordingDraft | undefined): asserts draft is RecordingDraft {
  if (!draft || !canAccess(draft)) throw new Error(vi.recordings.missing);
}

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined")
      return reject(new Error(vi.recordings.unavailable));
    const request = indexedDB.open(RECORDING_DB, 1);
    let blocked = false;
    request.onupgradeneeded = () => {
      const db = request.result;
      db.createObjectStore("recordings", { keyPath: "id" });
      const chunks = db.createObjectStore("chunks", {
        keyPath: ["recordingId", "index"],
      });
      chunks.createIndex("recordingId", "recordingId");
    };
    request.onblocked = () => {
      blocked = true;
      reject(new Error(vi.recordings.blocked));
    };
    request.onerror = () => reject(request.error);
    request.onsuccess = () => {
      if (blocked) {
        request.result.close();
        return;
      }
      request.result.onversionchange = () => request.result.close();
      resolve(request.result);
    };
  });
}

async function transaction<T>(
  stores: string[],
  mode: IDBTransactionMode,
  work: (
    tx: IDBTransaction,
    result: (value: T) => void,
    fail: (message: string) => void,
  ) => void,
): Promise<T> {
  const db = await open();
  return new Promise<T>((resolve, reject) => {
    let value: T;
    let failure: Error | undefined;
    const tx = db.transaction(
      stores,
      mode,
      mode === "readwrite" ? { durability: "strict" } : undefined,
    );
    tx.oncomplete = () => {
      db.close();
      resolve(value);
    };
    tx.onabort = () => {
      db.close();
      reject(failure || tx.error || new Error(vi.recordings.writeFailed));
    };
    const fail = (message: string) => {
      failure = new Error(message);
      tx.abort();
    };
    try {
      work(
        tx,
        (result) => {
          value = result;
        },
        fail,
      );
    } catch (error) {
      failure = error instanceof Error ? error : new Error(String(error));
      tx.abort();
    }
  });
}

export const recordingStore = {
  create(
    draft: Pick<
      RecordingDraft,
      "id" | "title" | "course" | "filename" | "mime"
    >,
  ): Promise<RecordingDraft> {
    if (!identity) return Promise.reject(new Error(vi.recordings.unavailable));
    const record: RecordingDraft = {
      ...draft,
      ownerId: identity.id,
      createdAt: Date.now(),
      updatedAt: Date.now(),
      state: "recording",
      bytes: 0,
      chunkCount: 0,
    };
    return transaction(["recordings"], "readwrite", (tx, done) => {
      tx.objectStore("recordings").add(record);
      done(record);
    });
  },
  list(): Promise<RecordingDraft[]> {
    return transaction(["recordings"], "readonly", (tx, done) => {
      tx.objectStore("recordings").getAll().onsuccess = (event) => {
        const rows = (event.target as IDBRequest<RecordingDraft[]>).result;
        done(rows.filter(canAccess).sort((a, b) => b.createdAt - a.createdAt));
      };
    });
  },
  append(id: string, index: number, blob: Blob): Promise<RecordingDraft> {
    return transaction(
      ["recordings", "chunks"],
      "readwrite",
      (tx, done, fail) => {
        const records = tx.objectStore("recordings");
        records.get(id).onsuccess = (event) => {
          const draft = (event.target as IDBRequest<RecordingDraft | undefined>)
            .result;
          try { requireAccess(draft); } catch { return fail(vi.recordings.missing); }
          if (
            draft.state !== "recording" ||
            index !== draft.chunkCount ||
            !blob.size
          )
            return fail(vi.recordings.sequenceError);
          if (draft.bytes + blob.size > MAX_RECORDING_BYTES)
            return fail(vi.recordings.tooLarge);
          tx.objectStore("chunks").add({
            recordingId: id,
            index,
            blob,
          } satisfies StoredChunk);
          const updated = {
            ...draft,
            bytes: draft.bytes + blob.size,
            chunkCount: index + 1,
            updatedAt: Date.now(),
          };
          records.put(updated);
          done(updated);
        };
      },
    );
  },
  finish(id: string, state: "ready" | "interrupted"): Promise<RecordingDraft> {
    return transaction(["recordings"], "readwrite", (tx, done, fail) => {
      const records = tx.objectStore("recordings");
      records.get(id).onsuccess = (event) => {
        const draft = (event.target as IDBRequest<RecordingDraft | undefined>)
          .result;
        try { requireAccess(draft); } catch { return fail(vi.recordings.missing); }
        const updated = {
          ...draft,
          state: draft.state === "recording" ? state : draft.state,
          updatedAt: Date.now(),
        };
        records.put(updated);
        done(updated);
      };
    });
  },
  markUploaded(id: string, lectureId: string): Promise<void> {
    return transaction(["recordings"], "readwrite", (tx, done, fail) => {
      const records = tx.objectStore("recordings");
      records.get(id).onsuccess = (event) => {
        const draft = (event.target as IDBRequest<RecordingDraft | undefined>)
          .result;
        try { requireAccess(draft); } catch { return fail(vi.recordings.missing); }
        if (draft.state === "recording")
          return fail(vi.recordings.missing);
        records.put({
          ...draft,
          uploadedLectureId: lectureId,
          updatedAt: Date.now(),
        });
        done();
      };
    });
  },
  read(id: string): Promise<{ draft: RecordingDraft; file: File }> {
    return transaction(
      ["recordings", "chunks"],
      "readonly",
      (tx, done, fail) => {
        tx.objectStore("recordings").get(id).onsuccess = (event) => {
          const draft = (event.target as IDBRequest<RecordingDraft | undefined>)
            .result;
          try { requireAccess(draft); } catch { return fail(vi.recordings.missing); }
          const chunks: Blob[] = [];
          let bytes = 0;
          const request = tx
            .objectStore("chunks")
            .openCursor(
              IDBKeyRange.bound([id, 0], [id, Number.MAX_SAFE_INTEGER]),
            );
          request.onsuccess = () => {
            const cursor = request.result;
            if (cursor) {
              const part = cursor.value as StoredChunk;
              if (part.index !== chunks.length || !(part.blob instanceof Blob))
                return fail(vi.recordings.sequenceError);
              bytes += part.blob.size;
              chunks.push(part.blob);
              cursor.continue();
            } else {
              if (chunks.length !== draft.chunkCount || bytes !== draft.bytes)
                return fail(vi.recordings.sequenceError);
              if (!bytes) return fail(vi.capture.emptyRecording);
              done({
                draft,
                file: new File(chunks, draft.filename, {
                  type: draft.mime,
                  lastModified: draft.createdAt,
                }),
              });
            }
          };
        };
      },
    );
  },
  remove(id: string): Promise<void> {
    return transaction(["recordings", "chunks"], "readwrite", (tx, done, fail) => {
      tx.objectStore("recordings").get(id).onsuccess = (event) => {
        const draft = (event.target as IDBRequest<RecordingDraft | undefined>).result;
        try { requireAccess(draft); } catch { return fail(vi.recordings.missing); }
        tx.objectStore("recordings").delete(id);
        const request = tx.objectStore("chunks").index("recordingId").openCursor(IDBKeyRange.only(id));
        request.onsuccess = () => {
          const cursor = request.result;
          if (cursor) { cursor.delete(); cursor.continue(); }
        };
        done();
      };
    });
  },
};

// The browser releases a lock when the tab dies; no timestamp can steal a live recording.
export async function acquireRecordingLock(id: string): Promise<() => void> {
  if (!navigator.locks) throw new Error(vi.recordings.locksUnavailable);
  return new Promise((resolve, reject) => {
    void navigator.locks
      .request(
        `lectureflow.recording.${id}`,
        { ifAvailable: true },
        async (lock) => {
          if (!lock) {
            reject(new Error(vi.recordings.inUse));
            return;
          }
          await new Promise<void>((release) => resolve(release));
        },
      )
      .catch(reject);
  });
}

export async function withRecordingLock<T>(
  id: string,
  action: () => Promise<T>,
): Promise<T> {
  const release = await acquireRecordingLock(id);
  try {
    return await action();
  } finally {
    release();
  }
}

export async function recoverRecording(id: string) {
  return withRecordingLock(id, async () => {
    await recordingStore.finish(id, "interrupted");
    return recordingStore.read(id);
  });
}

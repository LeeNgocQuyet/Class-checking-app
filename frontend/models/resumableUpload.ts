import { api, ApiError } from "@/lib/http";
import { vi } from "@/content/vi";
import type { Lecture } from "./types";
import type { UploadInput } from "./api";

const CHUNK_SIZE = 1024 * 1024;
type Session = {
  id: string;
  status: string;
  chunk_size: number;
  received: number[];
};
const memoryKeys = new Map<string, string>();

async function digest(bytes: ArrayBuffer) {
  return Array.from(
    new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
  )
    .map((value) => value.toString(16).padStart(2, "0"))
    .join("");
}

function sessionKey(identity: string, renew = false) {
  const storageKey = `lectureflow.upload.v1.${identity}`;
  let key = memoryKeys.get(identity) ?? identity;
  try {
    key = localStorage.getItem(storageKey) || key;
  } catch {
    /* Storage can be disabled. */
  }
  if (renew) key = crypto.randomUUID();
  memoryKeys.set(identity, key);
  try {
    localStorage.setItem(storageKey, key);
  } catch {
    /* Same-page retry still works. */
  }
  return key;
}

async function request<T>(
  path: string,
  init: RequestInit,
  signal?: AbortSignal,
): Promise<T> {
  for (let attempt = 0; ; attempt++) {
    signal?.throwIfAborted();
    const controller = new AbortController();
    const abort = () => controller.abort();
    signal?.addEventListener("abort", abort, { once: true });
    const timeout = setTimeout(abort, 30_000);
    try {
      return await api<T>(path, { ...init, signal: controller.signal });
    } catch (error) {
      signal?.throwIfAborted();
      const retryable =
        !(error instanceof ApiError) ||
        error.status >= 500 ||
        [408, 429].includes(error.status);
      if (!retryable) throw error;
      if (attempt === 2) throw new Error(vi.upload.interrupted);
    } finally {
      clearTimeout(timeout);
      signal?.removeEventListener("abort", abort);
    }
    await new Promise<void>((resolve) =>
      setTimeout(resolve, 500 * 2 ** attempt),
    );
  }
}

export async function resumableUpload({
  media,
  title,
  course,
  source,
  onProgress,
  onTransfer,
  signal,
}: UploadInput): Promise<Lecture> {
  if (!media.size) throw new Error(vi.upload.empty);
  if (media.size > 250 * CHUNK_SIZE)
    throw new Error(vi.home.uploadTooLarge(250));
  const suffix = /\.[^.]+$/.exec(media.name)?.[0].toLowerCase();
  if (!suffix || ![".mp3", ".mp4", ".webm", ".wav", ".m4a"].includes(suffix))
    throw new Error(vi.upload.format);
  const hashes: string[] = [];
  onProgress?.(vi.upload.checking);
  // Hash one part at a time: memory stays bounded even for 250 MB recordings.
  for (let offset = 0; offset < media.size; offset += CHUNK_SIZE) {
    signal?.throwIfAborted();
    hashes.push(
      await digest(
        await media.slice(offset, offset + CHUNK_SIZE).arrayBuffer(),
      ),
    );
  }
  const manifest = {
    title: title.trim() || media.name.replace(/\.[^.]+$/, ""),
    course: course.trim(),
    source,
    suffix,
    size: media.size,
    hashes,
  };
  const identity = await digest(
    new TextEncoder().encode(JSON.stringify(manifest)).buffer,
  );
  const create = (key: string) =>
    request<Session>(
      "/uploads",
      {
        method: "POST",
        headers: { "Idempotency-Key": key },
        body: JSON.stringify(manifest),
      },
      signal,
    );
  let session: Session;
  try {
    session = await create(sessionKey(identity));
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 410) throw error;
    session = await create(sessionKey(identity, true));
  }
  if (session.chunk_size !== CHUNK_SIZE) throw new Error(vi.upload.protocol);
  const received = new Set(session.received);
  onProgress?.(vi.upload.progress(received.size, hashes.length));
  const transferred = () =>
    [...received].reduce(
      (bytes, index) =>
        bytes + Math.min(CHUNK_SIZE, media.size - index * CHUNK_SIZE),
      0,
    );
  onTransfer?.(transferred(), media.size);
  for (let index = 0; index < hashes.length; index++) {
    if (received.has(index)) continue;
    await request<Session>(
      `/uploads/${session.id}/chunks/${index}`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/octet-stream" },
        body: media.slice(index * CHUNK_SIZE, (index + 1) * CHUNK_SIZE),
      },
      signal,
    );
    received.add(index);
    onProgress?.(vi.upload.progress(received.size, hashes.length));
    onTransfer?.(transferred(), media.size);
  }
  onProgress?.(vi.upload.finishing);
  return request<Lecture>(
    `/uploads/${session.id}/complete`,
    { method: "POST" },
    signal,
  );
}

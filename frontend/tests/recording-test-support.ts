import { IDBFactory, IDBKeyRange } from "fake-indexeddb";
import { Blob, File } from "node:buffer";
import { webcrypto } from "node:crypto";
import { vi } from "vitest";

export function installRecordingBrowser() {
  const held = new Set<string>();
  const locks = {
    request: vi.fn(
      async (
        name: string,
        _options: unknown,
        callback: (lock: object | null) => Promise<unknown>,
      ) => {
        if (held.has(name)) return callback(null);
        held.add(name);
        try {
          return await callback({ name });
        } finally {
          held.delete(name);
        }
      },
    ),
  };
  vi.stubGlobal("indexedDB", new IDBFactory());
  vi.stubGlobal("IDBKeyRange", IDBKeyRange);
  vi.stubGlobal("Blob", Blob);
  vi.stubGlobal("File", File);
  vi.stubGlobal("crypto", webcrypto);
  vi.stubGlobal("navigator", {
    locks,
    storage: { persist: vi.fn().mockResolvedValue(true) },
  });
  return { held, locks };
}

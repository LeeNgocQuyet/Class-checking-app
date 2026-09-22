"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  recordingStore,
  withRecordingLock,
  type RecordingDraft,
} from "@/models/recordings";

export function useSavedRecordingsViewModel(
  onUpload: (file: File, draft: RecordingDraft) => Promise<void>,
) {
  const [drafts, setDrafts] = useState<RecordingDraft[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [deleteId, setDeleteId] = useState<string | null>(null);
  const [download, setDownload] = useState<{
    url: string;
    filename: string;
  } | null>(null);
  const active = useRef(false);
  const mounted = useRef(false);
  const objectUrl = useRef("");
  const refresh = useCallback(async () => {
    try {
      const rows = await recordingStore.list();
      if (mounted.current) {
        setDrafts(rows);
        setError("");
      }
    } catch (error) {
      if (mounted.current) setError((error as Error).message);
    }
  }, []);
  useEffect(() => {
    mounted.current = true;
    void refresh();
    const focused = () => {
      if (!active.current) void refresh();
    };
    window.addEventListener("focus", focused);
    const timer = setInterval(focused, 5000);
    return () => {
      mounted.current = false;
      clearInterval(timer);
      window.removeEventListener("focus", focused);
      if (objectUrl.current) URL.revokeObjectURL(objectUrl.current);
    };
  }, [refresh]);

  async function run(action: () => Promise<void>) {
    if (active.current) return;
    active.current = true;
    setBusy(true);
    setError("");
    try {
      await action();
      await refresh();
    } catch (error) {
      if (mounted.current) setError((error as Error).message);
    } finally {
      active.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  function restore(draft: RecordingDraft) {
    return run(() =>
      withRecordingLock(draft.id, async () => {
        await recordingStore.finish(draft.id, "interrupted");
        const saved = await recordingStore.read(draft.id);
        await onUpload(saved.file, saved.draft);
      }),
    );
  }
  function prepareDownload(draft: RecordingDraft) {
    return run(() =>
      withRecordingLock(draft.id, async () => {
        await recordingStore.finish(draft.id, "interrupted");
        const saved = await recordingStore.read(draft.id);
        if (!mounted.current) return;
        if (objectUrl.current) URL.revokeObjectURL(objectUrl.current);
        objectUrl.current = URL.createObjectURL(saved.file);
        setDownload({ url: objectUrl.current, filename: saved.file.name });
      }),
    );
  }
  function remove(draft: RecordingDraft) {
    return run(() =>
      withRecordingLock(draft.id, async () => {
        await recordingStore.remove(draft.id);
        if (objectUrl.current) {
          URL.revokeObjectURL(objectUrl.current);
          objectUrl.current = "";
        }
        if (mounted.current) setDownload(null);
        if (mounted.current) setDeleteId(null);
      }),
    );
  }
  return {
    drafts,
    error,
    busy,
    deleteId,
    setDeleteId,
    download,
    refresh,
    restore,
    prepareDownload,
    remove,
  };
}
export type SavedRecordingsViewModel = ReturnType<
  typeof useSavedRecordingsViewModel
>;

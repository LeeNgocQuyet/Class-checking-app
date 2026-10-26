"use client";
import { useEffect, useRef, useState } from "react";
import { vi } from "@/content/vi";
import {
  acquireRecordingLock,
  MAX_RECORDING_BYTES,
  recordingStore,
  type RecordingDraft,
} from "@/models/recordings";
export type CaptureProps = {
  onCapture: (file: File, draft?: RecordingDraft) => void;
  onActive: (active: boolean) => void;
  disabled: boolean;
  title?: string;
  course?: string;
  uploadMaxMb?: number;
};
export function useCaptureViewModel({
  onCapture,
  onActive,
  disabled,
  title = "",
  course = "",
  uploadMaxMb = 250,
}: CaptureProps) {
  const [recording, setRecording] = useState(false);
  const [preparing, setPreparing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [savedBytes, setSavedBytes] = useState(0);
  const [error, setError] = useState("");
  const [storageNotice, setStorageNotice] = useState("");
  const [includeMic, setIncludeMic] = useState(true);
  const [download, setDownload] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const streams = useRef<MediaStream[]>([]);
  const context = useRef<AudioContext | null>(null);
  const mounted = useRef(true);
  const active = useRef(false);
  const departing = useRef(false);
  const startedAt = useRef(0);
  const downloadRef = useRef("");
  const captureCallback = useRef(onCapture);
  useEffect(() => {
    captureCallback.current = onCapture;
  }, [onCapture]);
  function cleanup() {
    streams.current.forEach((s) => s.getTracks().forEach((t) => t.stop()));
    streams.current = [];
    void context.current?.close().catch(() => {});
    context.current = null;
  }
  function stop() {
    if (recorder.current?.state === "recording") recorder.current.stop();
  }
  useEffect(() => {
    mounted.current = true;
    const pagehide = () => {
      departing.current = true;
      stop();
    };
    window.addEventListener("pagehide", pagehide);
    return () => {
      mounted.current = false;
      stop();
      cleanup();
      window.removeEventListener("pagehide", pagehide);
      if (downloadRef.current) URL.revokeObjectURL(downloadRef.current);
    };
  }, []);
  useEffect(() => {
    if (!recording) return;
    const timer = setInterval(() => {
      const elapsed = Math.floor((Date.now() - startedAt.current) / 1000);
      setSeconds(elapsed);
      if (elapsed >= 600) stop();
    }, 1000);
    return () => clearInterval(timer);
  }, [recording]);
  useEffect(() => {
    if (!recording && !saving && !preparing) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [recording, saving, preparing]);
  async function start() {
    if (disabled || active.current) return;
    active.current = true;
    departing.current = false;
    if (downloadRef.current) URL.revokeObjectURL(downloadRef.current);
    downloadRef.current = "";
    setDownload("");
    setError("");
    setStorageNotice("");
    setSavedBytes(0);
    setPreparing(true);
    onActive(true);
    let release: (() => void) | undefined;
    let draft: RecordingDraft | undefined;
    try {
      if (window.isSecureContext === false)
        throw new Error(vi.ui.secureRequired);
      if (!navigator.mediaDevices?.getDisplayMedia)
        throw new Error(vi.capture.unsupportedBrowser);
      // Request the picker before any storage awaits, preserving user activation.
      const display = await navigator.mediaDevices.getDisplayMedia({
        video: true,
        audio: true,
      });
      streams.current.push(display);
      if (!mounted.current) throw new Error(vi.capture.startFailed);
      if (!display.getAudioTracks().length)
        throw new Error(vi.capture.missingTabAudio);
      const audioContext = new AudioContext();
      context.current = audioContext;
      await audioContext.resume();
      const destination = audioContext.createMediaStreamDestination();
      audioContext
        .createMediaStreamSource(new MediaStream(display.getAudioTracks()))
        .connect(destination);
      if (includeMic) {
        const mic = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true },
        });
        streams.current.push(mic);
        audioContext.createMediaStreamSource(mic).connect(destination);
      }
      const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : "audio/webm";
      const id = crypto.randomUUID();
      release = await acquireRecordingLock(id);
      draft = await recordingStore.create({
        id,
        title: title.trim() || `Meet ${new Date().toLocaleString("vi-VN")}`,
        course: course.trim(),
        filename: `meet-${id}.webm`,
        mime,
      });
      if (
        !mounted.current ||
        display.getVideoTracks()[0]?.readyState === "ended"
      )
        throw new Error(vi.capture.startFailed);
      // Persistence is advisory: browsers may deny it; writes still have to commit.
      if (!navigator.storage?.persist)
        setStorageNotice(vi.recordings.bestEffort);
      void navigator.storage
        ?.persist?.()
        .then((persistent) => {
          if (mounted.current && !persistent)
            setStorageNotice(vi.recordings.bestEffort);
        })
        .catch(() => {
          if (mounted.current) setStorageNotice(vi.recordings.bestEffort);
        });
      const currentDraft = draft;
      const mediaRecorder = new MediaRecorder(destination.stream, {
        mimeType: mime,
      });
      recorder.current = mediaRecorder;
      const chunks: Blob[] = [];
      let bytes = 0;
      let queue = Promise.resolve();
      let storageFailed = false;
      let interrupted = false;
      let index = 0;
      const maxBytes = Math.min(MAX_RECORDING_BYTES, uploadMaxMb * 1024 * 1024);
      const fail = (message: string) => {
        interrupted = true;
        if (mounted.current) setError(message);
        stop();
      };
      mediaRecorder.ondataavailable = (event) => {
        if (!event.data.size) return;
        chunks.push(event.data); // Retain a RAM fallback if a storage write fails.
        bytes += event.data.size;
        const capturedBytes = bytes;
        const partIndex = index++;
        queue = queue.then(async () => {
          if (storageFailed) return; // Never append past a failed part and hide a gap.
          try {
            if (capturedBytes > maxBytes)
              throw new Error(vi.recordings.tooLarge);
            const saved = await recordingStore.append(
              id,
              partIndex,
              event.data,
            );
            if (mounted.current) setSavedBytes(saved.bytes);
          } catch {
            storageFailed = true;
            fail(
              capturedBytes > maxBytes
                ? vi.recordings.tooLarge
                : vi.recordings.writeFailed,
            );
          }
        });
      };
      mediaRecorder.onerror = () => fail(vi.recordings.captureFailed);
      mediaRecorder.onstop = () => {
        cleanup();
        if (mounted.current) {
          setRecording(false);
          setSaving(true);
        }
        void (async () => {
          let completed: RecordingDraft | undefined;
          try {
            await queue;
            completed = await recordingStore.finish(
              id,
              interrupted || departing.current || !mounted.current
                ? "interrupted"
                : "ready",
            );
          } catch {
            storageFailed = true;
            if (mounted.current) setError(vi.recordings.writeFailed);
          } finally {
            release?.();
            recorder.current = null;
            active.current = false;
            if (mounted.current) {
              setSaving(false);
              onActive(false);
            }
          }
          if (!mounted.current) return;
          const blob = new Blob(chunks, { type: mime });
          if (!blob.size) {
            setError(vi.capture.emptyRecording);
            return;
          }
          if (downloadRef.current) URL.revokeObjectURL(downloadRef.current);
          const url = URL.createObjectURL(blob);
          downloadRef.current = url;
          setDownload(url);
          // Interrupted/quota-failed recordings require explicit review/recovery.
          if (
            !storageFailed &&
            !interrupted &&
            !departing.current &&
            completed
          ) {
            captureCallback.current(
              new File([blob], currentDraft.filename, {
                type: mime,
                lastModified: currentDraft.createdAt,
              }),
              completed,
            );
          }
        })();
      };
      display.getVideoTracks()[0].onended = stop;
      mediaRecorder.start(1000);
      startedAt.current = Date.now();
      setSeconds(0);
      setRecording(true);
    } catch (e) {
      cleanup();
      if (draft)
        await recordingStore.finish(draft.id, "interrupted").catch(() => {});
      release?.();
      active.current = false;
      if (mounted.current) {
        onActive(false);
        setError(e instanceof Error ? e.message : vi.capture.startFailed);
      }
    } finally {
      if (mounted.current) setPreparing(false);
    }
  }
  return {
    recording,
    preparing,
    saving,
    seconds,
    savedBytes,
    storageNotice,
    error,
    includeMic,
    setIncludeMic,
    download,
    stop,
    start,
    disabled,
  };
}
export type CaptureViewModel = ReturnType<typeof useCaptureViewModel>;

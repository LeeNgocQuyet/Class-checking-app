"use client";
import { useEffect, useRef, useState } from "react";
import { vi } from "@/content/vi";
export type CaptureProps = {
  onCapture: (file: File) => void;
  onActive: (active: boolean) => void;
  disabled: boolean;
};
export function useCaptureViewModel({
  onCapture,
  onActive,
  disabled,
}: CaptureProps) {
  const [recording, setRecording] = useState(false);
  const [preparing, setPreparing] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState("");
  const [includeMic, setIncludeMic] = useState(true);
  const [download, setDownload] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const streams = useRef<MediaStream[]>([]);
  const context = useRef<AudioContext | null>(null);
  const mounted = useRef(true);
  const downloadRef = useRef("");
  const captureCallback = useRef(onCapture);
  useEffect(() => {
    captureCallback.current = onCapture;
  }, [onCapture]);
  function cleanup() {
    streams.current.forEach((s) => s.getTracks().forEach((t) => t.stop()));
    streams.current = [];
    void context.current?.close();
    context.current = null;
  }
  function stop() {
    if (recorder.current?.state === "recording") recorder.current.stop();
  }
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      stop();
      cleanup();
      if (downloadRef.current) URL.revokeObjectURL(downloadRef.current);
    };
  }, []);
  useEffect(() => {
    if (!recording) return;
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [recording]);
  useEffect(() => {
    if (!recording) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [recording]);
  useEffect(() => {
    if (seconds >= 600 && recording) stop();
  }, [seconds, recording]);
  async function start() {
    setError("");
    setPreparing(true);
    onActive(true);
    try {
      if (!navigator.mediaDevices?.getDisplayMedia)
        throw new Error(vi.capture.unsupportedBrowser);
      const display = await navigator.mediaDevices.getDisplayMedia({
        video: true,
        audio: true,
      });
      streams.current.push(display);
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
      const mediaRecorder = new MediaRecorder(destination.stream, {
        mimeType: mime,
      });
      recorder.current = mediaRecorder;
      const chunks: BlobPart[] = [];
      mediaRecorder.ondataavailable = (e) => {
        if (e.data.size) chunks.push(e.data);
      };
      mediaRecorder.onstop = () => {
        cleanup();
        if (!mounted.current) return;
        setRecording(false);
        onActive(false);
        const blob = new Blob(chunks, { type: mime });
        if (!blob.size) {
          setError(vi.capture.emptyRecording);
          return;
        }
        if (downloadRef.current) URL.revokeObjectURL(downloadRef.current);
        const url = URL.createObjectURL(blob);
        downloadRef.current = url;
        setDownload(url);
        captureCallback.current(
          new File([blob], `meet-${Date.now()}.webm`, { type: mime }),
        );
      };
      display.getVideoTracks()[0].onended = stop;
      mediaRecorder.start(1000);
      setSeconds(0);
      setRecording(true);
    } catch (e) {
      cleanup();
      onActive(false);
      setError(e instanceof Error ? e.message : vi.capture.startFailed);
    } finally {
      setPreparing(false);
    }
  }

  return {
    recording,
    preparing,
    seconds,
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

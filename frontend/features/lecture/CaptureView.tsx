"use client";
import { useEffect, useState } from "react";
import { vi } from "@/content/vi";
import { Mic, Square, Radio, Download } from "lucide-react";
import { time } from "@/lib/presentation";
import type { CaptureViewModel } from "./useCaptureViewModel";
export function CaptureView({ vm }: { vm: CaptureViewModel }) {
  const [secure, setSecure] = useState(true);
  useEffect(() => setSecure(window.isSecureContext !== false), []);
  const {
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
  } = vm;
  return (
    <div className="capture-box">
      <div className={`capture-symbol ${recording ? "recording" : ""}`}>
        <Radio size={28} />
      </div>
      <h3>
        {recording ? vi.capture.recording(time(seconds)) : vi.capture.title}
      </h3>
      <p>{vi.capture.description}</p>
      <label className="check">
        <input
          type="checkbox"
          checked={includeMic}
          onChange={(e) => setIncludeMic(e.target.checked)}
          disabled={recording || preparing || vm.saving}
        />
        <Mic size={16} /> {vi.capture.includeMicrophone}
      </label>
      <small>{vi.capture.headphoneHint}</small>
      {recording ? (
        <button className="danger" onClick={stop}>
          <Square size={16} /> {vi.capture.stop}
        </button>
      ) : (
        <button
          className="primary"
          onClick={start}
          disabled={disabled || preparing || vm.saving || !secure}
        >
          {vm.saving
            ? vi.recordings.saving
            : preparing
              ? vi.capture.preparing
              : vi.capture.start}
        </button>
      )}
      {(recording || vm.saving) && (
        <p role="status">{vi.recordings.saved(vm.savedBytes)}</p>
      )}
      {!secure && (
        <div className="notice" role="status">
          {vi.ui.secureRequired}
        </div>
      )}
      {vm.storageNotice && <p className="notice">{vm.storageNotice}</p>}
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
      {download && (
        <a className="text-link" href={download} download="meet-recording.webm">
          <Download size={15} /> {vi.capture.download}
        </a>
      )}
    </div>
  );
}

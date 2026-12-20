"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  AudioWaveform,
  CheckCircle2,
  ChevronDown,
  LoaderCircle,
  Mic,
  Square,
  Upload,
  Volume2,
} from "lucide-react";
import {
  meetingAudioModel,
  type BenchmarkSummary,
  type EnhancementMode,
  type LiveMonitorMetrics,
  type MeetingAudioStatus,
  type MeetingProcessResult,
} from "@/models/meetingAudio";

function downsampleTo16k(input: Float32Array, inRate: number): Float32Array {
  if (inRate === 16000) return input;
  const ratio = inRate / 16000;
  const outLen = Math.floor(input.length / ratio);
  const out = new Float32Array(outLen);
  for (let i = 0; i < outLen; i++) {
    out[i] = input[Math.floor(i * ratio)] ?? 0;
  }
  return out;
}

function float32ToBase64(arr: Float32Array): string {
  const bytes = new Uint8Array(arr.buffer, arr.byteOffset, arr.byteLength);
  let binary = "";
  for (let i = 0; i < bytes.length; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

function encodeWav16k(chunks: Float32Array[]): Blob {
  let total = 0;
  for (const c of chunks) total += c.length;
  const buf = new ArrayBuffer(44 + total * 2);
  const view = new DataView(buf);
  const writeStr = (off: number, s: string) => {
    for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i));
  };
  writeStr(0, "RIFF");
  view.setUint32(4, 36 + total * 2, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, 16000, true);
  view.setUint32(28, 32000, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, "data");
  view.setUint32(40, total * 2, true);
  let offset = 44;
  for (const chunk of chunks) {
    for (let i = 0; i < chunk.length; i++) {
      const s = Math.max(-1, Math.min(1, chunk[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      offset += 2;
    }
  }
  return new Blob([buf], { type: "audio/wav" });
}

const MODE_LABELS: Record<EnhancementMode, string> = {
  zipenhancer_plus_agc: "Tự động lọc nhiễu & cân bằng giọng nói (ZipEnhancer + AGC)",
  zipenhancer_only: "Chỉ lọc nhiễu & khử dội âm (ZipEnhancer)",
  agc_only: "Chỉ cân bằng âm lượng gần–xa (Adaptive AGC)",
  raw: "Giữ nguyên âm thanh gốc",
};

const fmt = (v: number, digits = 1) => v.toFixed(digits).replace(".", ",");
const pct = (v: number) => `${(v * 100).toFixed(2).replace(".", ",")}%`;

export function MeetingAudioStudio() {
  const [status, setStatus] = useState<MeetingAudioStatus | null>(null);
  const [benchmark, setBenchmark] = useState<BenchmarkSummary | null>(null);
  const [mode, setMode] = useState<EnhancementMode>("zipenhancer_plus_agc");
  const [runAsr, setRunAsr] = useState(true);

  const [recording, setRecording] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState("");
  const [live, setLive] = useState<LiveMonitorMetrics | null>(null);
  const [bannerState, setBannerState] = useState<{
    severity: "ok" | "warning" | "critical";
    text: string;
    holdUntil: number;
  } | null>(null);
  const [result, setResult] = useState<MeetingProcessResult | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const recordedChunksRef = useRef<Float32Array[]>([]);
  const pendingBufRef = useRef<Float32Array[]>([]);
  const timerRef = useRef<number | null>(null);
  const sessionIdRef = useRef<string>("");
  const bannerHoldRef = useRef<{
    severity: "ok" | "warning" | "critical";
    holdUntil: number;
  }>({ severity: "ok", holdUntil: 0 });

  useEffect(() => {
    let active = true;
    meetingAudioModel
      .status()
      .then((st) => {
        if (active) setStatus(st);
      })
      .catch((err: Error) => {
        if (active) setError(err.message || "Không tải được trạng thái xử lý âm thanh.");
      });
    meetingAudioModel
      .benchmark()
      .then((bm) => {
        if (active) setBenchmark(bm);
      })
      .catch(() => {});
    return () => {
      active = false;
      stopStreamsOnly();
    };
  }, []);

  function stopStreamsOnly() {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    processorRef.current?.disconnect();
    processorRef.current = null;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
  }

  async function startMic() {
    setError("");
    setLive(null);
    setBannerState(null);
    bannerHoldRef.current = { severity: "ok", holdUntil: 0 };
    if (!navigator.mediaDevices?.getUserMedia) {
      setError(
        "Trình duyệt chưa hỗ trợ thu micro ở địa chỉ này. Hãy mở ứng dụng qua HTTPS.",
      );
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
      });
      const ctx = new AudioContext();
      const source = ctx.createMediaStreamSource(stream);
      const proc = ctx.createScriptProcessor(4096, 1, 1);

      recordedChunksRef.current = [];
      pendingBufRef.current = [];
      const sid = `mic-${Date.now()}`;
      sessionIdRef.current = sid;

      proc.onaudioprocess = (ev) => {
        const ch = ev.inputBuffer.getChannelData(0);
        const ds = downsampleTo16k(new Float32Array(ch), ctx.sampleRate);
        recordedChunksRef.current.push(ds);
        pendingBufRef.current.push(ds);
      };
      source.connect(proc);
      proc.connect(ctx.destination);

      streamRef.current = stream;
      audioCtxRef.current = ctx;
      processorRef.current = proc;
      setRecording(true);

      timerRef.current = window.setInterval(() => {
        if (pendingBufRef.current.length === 0) return;
        const batch = pendingBufRef.current.splice(0);
        let len = 0;
        for (const b of batch) len += b.length;
        const merged = new Float32Array(len);
        let off = 0;
        for (const b of batch) {
          merged.set(b, off);
          off += b.length;
        }
        void meetingAudioModel
          .monitorChunk(sid, float32ToBase64(merged))
          .then((metrics) => {
            setLive(metrics);
            const now = Date.now();
            const rank = { ok: 0, warning: 1, critical: 2 } as const;
            const cur = bannerHoldRef.current;
            const isHigherOrEqualAlert =
              metrics.severity !== "ok" &&
              rank[metrics.severity] >= rank[cur.severity];
            const holdExpired = now >= cur.holdUntil;

            if (isHigherOrEqualAlert) {
              const nextHold = now + 2500;
              bannerHoldRef.current = {
                severity: metrics.severity,
                holdUntil: nextHold,
              };
              setBannerState({
                severity: metrics.severity,
                text:
                  metrics.alert_message ||
                  (metrics.severity === "critical"
                    ? "Cảnh báo nghiêm trọng: Giọng nói quá nhỏ hoặc ở xa micro."
                    : "Cảnh báo: Âm lượng hơi nhỏ, hãy nói gần micro hơn."),
                holdUntil: nextHold,
              });
            } else if (holdExpired) {
              if (metrics.is_speech) {
                const nextHold = now + 1200;
                bannerHoldRef.current = { severity: "ok", holdUntil: nextHold };
                setBannerState({
                  severity: "ok",
                  text: "Âm lượng giọng nói đạt chuẩn rõ nét.",
                  holdUntil: nextHold,
                });
              } else {
                bannerHoldRef.current = { severity: "ok", holdUntil: 0 };
                setBannerState({
                  severity: "ok",
                  text: "Khoảng lặng phòng họp — tín hiệu nền ổn định.",
                  holdUntil: 0,
                });
              }
            }
          })
          .catch(() => {});
      }, 250);
    } catch (err) {
      stopStreamsOnly();
      setRecording(false);
      setError(
        err instanceof Error
          ? `Không truy cập được micro: ${err.message}`
          : "Không truy cập được micro.",
      );
    }
  }

  async function stopAndProcessMic() {
    const sid = sessionIdRef.current;
    stopStreamsOnly();
    setRecording(false);
    if (sid) {
      void meetingAudioModel.resetMonitor(sid).catch(() => {});
    }
    const chunks = recordedChunksRef.current;
    if (chunks.length === 0) {
      setError("Chưa thu được dữ liệu âm thanh nào.");
      return;
    }
    setProcessing(true);
    setError("");
    try {
      const wavBlob = encodeWav16k(chunks);
      const res = await meetingAudioModel.processWav(
        wavBlob,
        `cuoc_hop_${new Date().toISOString().slice(11, 19).replace(/:/g, "")}.wav`,
        mode,
        runAsr,
        false,
        "live_mic",
      );
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Xử lý bản thu thất bại.");
    } finally {
      setProcessing(false);
    }
  }

  async function handleUploadWav() {
    if (!selectedFile) {
      setError("Hãy chọn một tệp ghi âm .wav trước khi xử lý.");
      return;
    }
    setProcessing(true);
    setError("");
    try {
      const res = await meetingAudioModel.processWav(
        selectedFile,
        selectedFile.name,
        mode,
        runAsr,
        false,
        "upload",
      );
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể xử lý tệp WAV.");
    } finally {
      setProcessing(false);
    }
  }

  async function handleRunReferenceSample(sampleKey: string) {
    setProcessing(true);
    setError("");
    try {
      const res = await meetingAudioModel.processDemoSample(
        sampleKey,
        mode,
        runAsr,
      );
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể chạy bản thu chuẩn.");
    } finally {
      setProcessing(false);
    }
  }

  const modelsReady = Boolean(status?.zipenhancer_ready && status?.zipformer_ready);
  const meterPct = live
    ? Math.max(0, Math.min(100, ((live.rms_dbfs + 60) / 55) * 100))
    : 0;

  const activeSeverity = bannerState?.severity ?? live?.severity ?? "ok";
  const bannerTone =
    activeSeverity === "critical"
      ? "border-rose-300 bg-rose-50 text-rose-800"
      : activeSeverity === "warning"
        ? "border-amber-300 bg-amber-50 text-amber-900"
        : "border-emerald-300 bg-emerald-50 text-emerald-900";

  return (
    <div className="space-y-5">
      {error && (
        <div className="error" role="alert">
          <span>{error}</span>
          <button onClick={() => setError("")}>Đóng</button>
        </div>
      )}

      {/* Primary Live Meeting Monitoring Card */}
      <section className="panel space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <Mic size={20} className="text-[var(--green)]" />
              <h2 className="text-lg font-bold">
                Ghi âm &amp; Giám sát Chất lượng Giọng nói Phòng họp
              </h2>
            </div>
            <p className="text-sm text-[var(--muted)]">
              Theo dõi mức âm lượng theo thời gian thực để cảnh báo khi người nói ngồi
              xa micro, sau đó tự động lọc nhiễu, cân bằng giọng nói và tạo bản chép lời.
            </p>
          </div>
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
              modelsReady
                ? "bg-emerald-100 text-emerald-800"
                : "bg-amber-100 text-amber-800"
            }`}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                modelsReady ? "bg-emerald-600" : "bg-amber-500"
              }`}
            />
            {modelsReady
              ? "Xử lý ngoại tuyến sẵn sàng"
              : "Đang kiểm tra mô hình âm thanh"}
          </span>
        </div>

        {/* Compact Settings Row */}
        <div className="flex flex-wrap items-end justify-between gap-3 rounded-lg border border-[var(--line)] bg-[var(--paper)] p-3">
          <div className="flex flex-wrap items-center gap-4">
            <label className="flex flex-col gap-1 text-xs font-semibold text-[var(--muted)]">
              Chế độ xử lý âm thanh
              <select
                value={mode}
                disabled={recording || processing}
                onChange={(e) => setMode(e.target.value as EnhancementMode)}
                className="rounded-lg border border-[var(--line)] bg-white px-3 py-1.5 text-sm font-medium text-[var(--ink)]"
              >
                {(
                  [
                    "zipenhancer_plus_agc",
                    "zipenhancer_only",
                    "agc_only",
                    "raw",
                  ] as EnhancementMode[]
                ).map((m) => (
                  <option key={m} value={m}>
                    {MODE_LABELS[m]}
                  </option>
                ))}
              </select>
            </label>

            <label className="flex items-center gap-2 pt-4 text-sm font-medium text-[var(--ink)]">
              <input
                type="checkbox"
                checked={runAsr}
                disabled={processing}
                onChange={(e) => setRunAsr(e.target.checked)}
              />
              Tự động chuyển lời nói thành văn bản (Zipformer)
            </label>
          </div>

          <div>
            {!recording ? (
              <button
                className="primary"
                disabled={processing}
                onClick={() => void startMic()}
              >
                <Mic size={16} />
                Bắt đầu ghi âm &amp; giám sát
              </button>
            ) : (
              <button
                className="danger"
                onClick={() => void stopAndProcessMic()}
              >
                <Square size={16} />
                Dừng &amp; xử lý bản ghi
              </button>
            )}
          </div>
        </div>

        {/* Real-Time Acoustic Meter */}
        <div className="grid gap-3 text-sm sm:grid-cols-3">
          <div className="rounded-lg border border-[var(--line)] bg-[var(--paper)] p-3">
            <div className="text-xs font-semibold text-[var(--muted)]">
              Âm lượng tức thời
            </div>
            <div className="mt-1 text-xl font-bold">
              {live ? `${fmt(live.rms_dbfs, 1)} dBFS` : "— dBFS"}
            </div>
          </div>
          <div className="rounded-lg border border-[var(--line)] bg-[var(--paper)] p-3">
            <div className="text-xs font-semibold text-[var(--muted)]">
              Tỷ lệ tín hiệu / nhiễu (SNR)
            </div>
            <div className="mt-1 text-xl font-bold">
              {live ? `${fmt(live.snr_db, 1)} dB` : "— dB"}
            </div>
          </div>
          <div className="rounded-lg border border-[var(--line)] bg-[var(--paper)] p-3">
            <div className="text-xs font-semibold text-[var(--muted)]">
              Chênh lệch so với người gần mic
            </div>
            <div className="mt-1 text-xl font-bold">
              {live ? `${fmt(live.relative_drop_db, 1)} dB` : "— dB"}
            </div>
          </div>
        </div>

        <div className="h-3 w-full overflow-hidden rounded-full bg-slate-200">
          <div
            className={`h-full transition-all duration-100 ${
              live?.severity === "critical"
                ? "bg-rose-600"
                : live?.severity === "warning"
                  ? "bg-amber-500"
                  : "bg-emerald-600"
            }`}
            style={{ width: `${meterPct}%` }}
          />
        </div>

        <div
          className={`flex items-center gap-2 rounded-lg border px-4 py-3 text-sm font-semibold ${bannerTone}`}
          role="status"
        >
          {activeSeverity === "ok" ? (
            <CheckCircle2 size={18} />
          ) : (
            <AlertTriangle size={18} />
          )}
          <span>
            {bannerState?.text ||
              "Sẵn sàng giám sát micro phòng họp theo thời gian thực."}
          </span>
        </div>
      </section>

      {/* Secondary Clean Upload Card */}
      <section className="panel flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Upload size={18} className="text-[var(--green)]" />
            <h2 className="text-base font-bold">
              Xử lý Tệp Ghi âm Cuộc họp Có sẵn (.wav)
            </h2>
          </div>
          <p className="text-xs text-[var(--muted)]">
            Tải lên bản ghi phòng họp để tự động phát hiện đoạn nói nhỏ, khử nhiễu nền
            và chuyển giọng nói thành văn bản tiếng Việt.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="file"
            accept=".wav,audio/wav"
            disabled={processing || recording}
            onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
            className="text-sm"
          />
          <button
            className="primary"
            disabled={!selectedFile || processing || recording}
            onClick={() => void handleUploadWav()}
          >
            {processing ? (
              <LoaderCircle size={16} className="spin" />
            ) : (
              <AudioWaveform size={16} />
            )}
            Phân tích &amp; làm sạch tệp
          </button>
        </div>
      </section>

      {/* Processing Indicator */}
      {processing && (
        <section className="panel flex items-center gap-3" role="status">
          <LoaderCircle size={20} className="spin text-[var(--green)]" />
          <div>
            <strong>Đang xử lý âm thanh và nhận dạng tiếng nói...</strong>
            <p className="text-xs text-[var(--muted)]">
              Hệ thống đang lọc nhiễu bằng ZipEnhancer ONNX và chuyển lời nói thành văn bản cục bộ.
            </p>
          </div>
        </section>
      )}

      {/* Results & A/B Comparison */}
      {result && (
        <section className="panel space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-bold">
              Kết quả Xử lý ({result.filename})
            </h2>
            <span className="rounded-full bg-[var(--mint)] px-3 py-1 text-xs font-semibold text-[var(--green)]">
              Thời lượng: {fmt(result.duration_s, 1)}s · Thời gian xử lý:{" "}
              {fmt(result.processing_seconds, 2)}s
            </span>
          </div>

          <div className="grid gap-3 text-sm sm:grid-cols-4">
            <div className="rounded-lg border border-[var(--line)] bg-[var(--paper)] p-3">
              <div className="text-xs font-semibold text-[var(--muted)]">
                SNR Trung bình ↑
              </div>
              <div className="mt-1 text-lg font-bold text-emerald-700">
                {fmt(result.raw_metrics.mean_snr_db, 1)} →{" "}
                {fmt(result.enhanced_metrics.mean_snr_db, 1)} dB
              </div>
            </div>
            <div className="rounded-lg border border-[var(--line)] bg-[var(--paper)] p-3">
              <div className="text-xs font-semibold text-[var(--muted)]">
                Nhiễu nền ↓
              </div>
              <div className="mt-1 text-lg font-bold">
                {fmt(result.raw_metrics.noise_floor_dbfs, 1)} →{" "}
                {fmt(result.enhanced_metrics.noise_floor_dbfs, 1)} dBFS
              </div>
            </div>
            <div className="rounded-lg border border-[var(--line)] bg-[var(--paper)] p-3">
              <div className="text-xs font-semibold text-[var(--muted)]">
                Tỷ lệ đoạn nói nhỏ
              </div>
              <div className="mt-1 text-lg font-bold">
                {pct(result.raw_metrics.low_volume_speech_ratio)} →{" "}
                {pct(result.enhanced_metrics.low_volume_speech_ratio)}
              </div>
            </div>
            <div className="rounded-lg border border-[var(--line)] bg-[var(--paper)] p-3">
              <div className="text-xs font-semibold text-[var(--muted)]">
                Cảnh báo phát hiện
              </div>
              <div className="mt-1 text-lg font-bold text-amber-700">
                {result.warnings.length} đoạn
              </div>
            </div>
          </div>

          {result.warnings.length > 0 && (
            <div className="space-y-1.5 rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-sm">
              <strong className="text-amber-900">
                Các mốc thời gian có giọng nói nhỏ / ở xa micro:
              </strong>
              <ul className="list-disc space-y-1 pl-5 text-xs text-amber-950">
                {result.warnings.map((w, idx) => (
                  <li key={idx}>
                    <span className="font-bold uppercase">[{w.severity}]</span>{" "}
                    {w.message}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-2 rounded-lg border border-[var(--line)] p-3">
              <strong className="text-sm">Âm thanh gốc</strong>
              <audio
                controls
                className="w-full"
                src={`data:audio/wav;base64,${result.raw_wav_b64}`}
              />
              {runAsr && (
                <div className="rounded-md bg-[var(--paper)] p-3 text-sm">
                  <div className="mb-1 text-xs font-semibold text-[var(--muted)]">
                    Bản chép lời (Âm thanh gốc):
                  </div>
                  {result.raw_transcript || <em>(Không nhận dạng được lời nói)</em>}
                </div>
              )}
            </div>

            <div className="space-y-2 rounded-lg border border-emerald-300 bg-emerald-50/30 p-3">
              <strong className="text-sm text-emerald-900">
                Sau xử lý âm thanh
              </strong>
              <audio
                controls
                className="w-full"
                src={`data:audio/wav;base64,${result.enhanced_wav_b64}`}
              />
              {runAsr && (
                <div className="rounded-md bg-white p-3 text-sm">
                  <div className="mb-1 text-xs font-semibold text-emerald-800">
                    Bản chép lời (Sau tăng cường):
                  </div>
                  {result.enhanced_transcript || (
                    <em>(Không nhận dạng được lời nói)</em>
                  )}
                </div>
              )}
            </div>
          </div>
        </section>
      )}

      {/* Collapsed-by-default Evaluation & Reference Drawer (clean production surface) */}
      {(benchmark?.available || (status?.demo_samples?.length ?? 0) > 0) && (
        <details className="panel">
          <summary className="flex cursor-pointer list-none items-center justify-between text-sm font-semibold text-[var(--muted)]">
            <span>Thông tin đánh giá &amp; bản thu kiểm chuẩn hệ thống</span>
            <ChevronDown size={16} />
          </summary>

          <div className="mt-4 space-y-4 border-t border-[var(--line)] pt-4">
            {(status?.demo_samples?.length ?? 0) > 0 && (
              <div className="space-y-2">
                <div className="text-xs font-semibold uppercase tracking-wide text-[var(--muted)]">
                  Bản thu kiểm chuẩn nhanh
                </div>
                <div className="flex flex-wrap gap-2">
                  {status?.demo_samples.map((s) => (
                    <button
                      key={s.key}
                      disabled={processing || recording}
                      title={s.description}
                      onClick={() => void handleRunReferenceSample(s.key)}
                    >
                      <Volume2 size={15} />
                      {s.label}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {benchmark?.available &&
              benchmark.corpus &&
              benchmark.distances &&
              benchmark.per_distance && (
                <div className="space-y-3 overflow-x-auto">
                  <p className="text-xs text-[var(--muted)]">
                    Đánh giá trên {benchmark.corpus.utterances_count} câu{" "}
                    {benchmark.corpus.source} (Baseline sạch: Offline WER{" "}
                    {pct(benchmark.corpus.clean_baseline_offline_wer)}) và{" "}
                    {benchmark.meeting_multiturn?.sessions_count ?? 5} phiên họp
                    gần–xa (SNR{" "}
                    {fmt(benchmark.meeting_multiturn?.raw_mean_snr_db ?? 0, 1)} →{" "}
                    {fmt(
                      benchmark.meeting_multiturn?.enhanced_mean_snr_db ?? 0,
                      1,
                    )}{" "}
                    dB, Recall cảnh báo{" "}
                    {pct(
                      benchmark.meeting_multiturn?.warning_detector
                        .window_recall ?? 0,
                    )}
                    , Báo sai im lặng{" "}
                    {pct(
                      benchmark.meeting_multiturn?.warning_detector
                        .silence_false_alarm_rate ?? 0,
                    )}
                    ).
                  </p>
                  {benchmark.distances.map(([dk, dl]) => (
                    <div key={dk}>
                      <h3 className="mb-1 text-xs font-bold">{dl}</h3>
                      <table className="w-full border-collapse text-xs">
                        <thead>
                          <tr className="bg-[var(--paper)] text-left">
                            <th className="border border-[var(--line)] p-2">
                              Cấu hình
                            </th>
                            <th className="border border-[var(--line)] p-2 text-right">
                              Âm lượng
                            </th>
                            <th className="border border-[var(--line)] p-2 text-right">
                              PESQ ↑
                            </th>
                            <th className="border border-[var(--line)] p-2 text-right">
                              STOI ↑
                            </th>
                            <th className="border border-[var(--line)] p-2 text-right">
                              SI-SDR ↑
                            </th>
                            <th className="border border-[var(--line)] p-2 text-right">
                              Offline WER ↓
                            </th>
                            <th className="border border-[var(--line)] p-2 text-right">
                              Streaming WER ↓
                            </th>
                          </tr>
                        </thead>
                        <tbody>
                          {(benchmark.modes ?? []).map(([mk]) => {
                            const r = benchmark.per_distance?.[dk]?.[mk];
                            if (!r) return null;
                            return (
                              <tr
                                key={mk}
                                className={
                                  mk === "zipenhancer_plus_agc"
                                    ? "bg-emerald-50 font-semibold"
                                    : ""
                                }
                              >
                                <td className="border border-[var(--line)] p-2">
                                  {r.label}
                                </td>
                                <td className="border border-[var(--line)] p-2 text-right">
                                  {fmt(r.active_speech_dbfs, 1)} dBFS
                                </td>
                                <td className="border border-[var(--line)] p-2 text-right">
                                  {fmt(r.pesq_mos, 3)} ± {fmt(r.pesq_std, 2)}
                                </td>
                                <td className="border border-[var(--line)] p-2 text-right">
                                  {fmt(r.stoi, 3)} ± {fmt(r.stoi_std, 2)}
                                </td>
                                <td className="border border-[var(--line)] p-2 text-right">
                                  {fmt(r.si_sdr_db, 2)} dB
                                </td>
                                <td className="border border-[var(--line)] p-2 text-right">
                                  {pct(r.zipformer_offline_wer)}
                                </td>
                                <td className="border border-[var(--line)] p-2 text-right">
                                  {pct(r.zipformer_streaming_wer)}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  ))}
                </div>
              )}
          </div>
        </details>
      )}
    </div>
  );
}

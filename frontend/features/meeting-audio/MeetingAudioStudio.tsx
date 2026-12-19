"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  AudioWaveform,
  CheckCircle2,
  LoaderCircle,
  Mic,
  Play,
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

const fmt = (v: number, digits = 1) => v.toFixed(digits).replace(".", ",");
const pct = (v: number) => `${(v * 100).toFixed(2).replace(".", ",")}%`;

export function MeetingAudioStudio() {
  const [status, setStatus] = useState<MeetingAudioStatus | null>(null);
  const [benchmark, setBenchmark] = useState<BenchmarkSummary | null>(null);
  const [mode, setMode] = useState<EnhancementMode>("zipenhancer_plus_agc");
  const [runAsr, setRunAsr] = useState(true);
  const [saveRecording, setSaveRecording] = useState(false);

  const [recording, setRecording] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState("");
  const [live, setLive] = useState<LiveMonitorMetrics | null>(null);
  const [result, setResult] = useState<MeetingProcessResult | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [showBenchmark, setShowBenchmark] = useState(false);

  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const recordedChunksRef = useRef<Float32Array[]>([]);
  const pendingBufRef = useRef<Float32Array[]>([]);
  const timerRef = useRef<number | null>(null);
  const sessionIdRef = useRef<string>("");

  useEffect(() => {
    let active = true;
    meetingAudioModel
      .status()
      .then((st) => {
        if (active) setStatus(st);
      })
      .catch((err: Error) => {
        if (active) setError(err.message || "Không tải được trạng thái module âm thanh.");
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
    if (!navigator.mediaDevices?.getUserMedia) {
      setError(
        "Trình duyệt chưa hỗ trợ thu micro ở địa chỉ này. Hãy mở qua http://127.0.0.1:3000 hoặc HTTPS.",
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
          .then((metrics) => setLive(metrics))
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
        `live_mic_${Date.now()}.wav`,
        mode,
        runAsr,
        saveRecording,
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
      setError("Hãy chọn một tệp .wav trước khi phân tích.");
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

  async function handleRunDemo(sampleKey: string) {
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
      setError(err instanceof Error ? err.message : "Không thể chạy mẫu demo.");
    } finally {
      setProcessing(false);
    }
  }

  const meterPct = live
    ? Math.max(0, Math.min(100, ((live.rms_dbfs + 60) / 55) * 100))
    : 0;

  const bannerTone =
    live?.severity === "critical"
      ? "border-rose-300 bg-rose-50 text-rose-800"
      : live?.severity === "warning"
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

      {/* Status & Controls Bar */}
      <section className="panel space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold">
              Cấu hình Xử lý Âm thanh Phòng họp (100% Offline ONNX)
            </h2>
            <p className="text-sm text-[var(--muted)]">
              ZipEnhancer Transformer khử nhiễu/dội âm, Speech-Gated Adaptive AGC
              cân bằng giọng gần–xa và Zipformer-VI-30M nhận dạng tiếng Việt cục bộ.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 text-xs font-semibold">
            <span
              className={`rounded-full px-3 py-1 ${
                status?.zipenhancer_ready
                  ? "bg-emerald-100 text-emerald-800"
                  : "bg-amber-100 text-amber-800"
              }`}
            >
              {status?.zipenhancer_ready
                ? "ZipEnhancer ONNX: Sẵn sàng"
                : "ZipEnhancer ONNX: Chưa tải"}
            </span>
            <span
              className={`rounded-full px-3 py-1 ${
                status?.zipformer_ready
                  ? "bg-emerald-100 text-emerald-800"
                  : "bg-amber-100 text-amber-800"
              }`}
            >
              {status?.zipformer_ready
                ? "Zipformer-VI-30M: Sẵn sàng"
                : "Zipformer-VI-30M: Chưa tải"}
            </span>
          </div>
        </div>

        <div className="grid gap-3 md:grid-cols-3">
          <label className="flex flex-col gap-1 text-sm font-semibold">
            Chế độ tăng cường âm thanh
            <select
              value={mode}
              disabled={recording || processing}
              onChange={(e) => setMode(e.target.value as EnhancementMode)}
              className="rounded-lg border border-[var(--line)] bg-white px-3 py-2 font-normal"
            >
              {(status?.modes ?? [
                {
                  id: "zipenhancer_plus_agc",
                  label: "ZipEnhancer + Adaptive AGC (Đề xuất)",
                },
                {
                  id: "zipenhancer_only",
                  label: "ZipEnhancer Transformer (ONNX)",
                },
                { id: "agc_only", label: "Speech-Gated Adaptive AGC" },
                { id: "raw", label: "Raw (Gốc chưa xử lý)" },
              ]).map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          </label>

          <label className="flex items-center gap-2 self-end rounded-lg border border-[var(--line)] bg-[var(--paper)] px-3 py-2 text-sm font-medium">
            <input
              type="checkbox"
              checked={runAsr}
              disabled={processing}
              onChange={(e) => setRunAsr(e.target.checked)}
            />
            Chạy đối chứng nhận dạng Zipformer (Trước &amp; Sau)
          </label>

          <label className="flex items-center gap-2 self-end rounded-lg border border-[var(--line)] bg-[var(--paper)] px-3 py-2 text-sm font-medium">
            <input
              type="checkbox"
              checked={saveRecording}
              disabled={processing}
              onChange={(e) => setSaveRecording(e.target.checked)}
            />
            Lưu bản thu micro vào thư mục real-recordings
          </label>
        </div>
      </section>

      {/* Section 1: Live Mic Monitoring */}
      <section className="panel space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Mic size={20} className="text-[var(--green)]" />
            <h2 className="text-lg font-bold">
              1. Giám sát Micro Trực tiếp &amp; Cảnh báo Nói bé (250ms)
            </h2>
          </div>
          <div className="flex flex-wrap gap-2">
            {!recording ? (
              <button
                className="primary"
                disabled={processing}
                onClick={() => void startMic()}
              >
                <Mic size={16} />
                Bắt đầu Thu &amp; Giám sát Micro
              </button>
            ) : (
              <button
                className="danger"
                onClick={() => void stopAndProcessMic()}
              >
                <Square size={16} />
                Dừng &amp; Chạy Tăng cường + Zipformer
              </button>
            )}
          </div>
        </div>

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
              SNR ước lượng (300–2800 Hz)
            </div>
            <div className="mt-1 text-xl font-bold">
              {live ? `${fmt(live.snr_db, 1)} dB` : "— dB"}
            </div>
          </div>
          <div className="rounded-lg border border-[var(--line)] bg-[var(--paper)] p-3">
            <div className="text-xs font-semibold text-[var(--muted)]">
              Độ tụt so với người gần mic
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
          className={`flex items-center gap-2 rounded-lg border-2 px-4 py-3 text-sm font-semibold ${bannerTone}`}
          role="status"
        >
          {live?.severity === "ok" || !live ? (
            <CheckCircle2 size={18} />
          ) : (
            <AlertTriangle size={18} />
          )}
          <span>
            {live
              ? live.alert_message ||
                (live.is_speech
                  ? "Âm lượng giọng nói đạt chuẩn rõ nét."
                  : "Khoảng lặng phòng họp — không kích hoạt cảnh báo sai.")
              : 'Sẵn sàng. Bấm "Bắt đầu Thu" rồi thử nói sát micro (0,5m) và lùi ra xa (2–4m) để xem cảnh báo tức thời.'}
          </span>
        </div>
      </section>

      {/* Section 2: Upload WAV or Explicit Demo Fixtures */}
      <section className="grid gap-4 lg:grid-cols-2">
        <div className="panel space-y-3">
          <div className="flex items-center gap-2">
            <Upload size={18} className="text-[var(--green)]" />
            <h2 className="text-base font-bold">
              2. Tải Tệp WAV Cuộc họp để Chẩn đoán &amp; Làm sạch
            </h2>
          </div>
          <p className="text-xs text-[var(--muted)]">
            Hỗ trợ tệp WAV thực tế (tối đa 50 MB / 5 phút). Hệ thống tự động đổi
            tần số về 16 kHz, phát hiện đoạn nói bé và đối chứng Trước–Sau.
          </p>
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
              Phân tích &amp; Tăng cường
            </button>
          </div>
        </div>

        <div className="panel space-y-3">
          <div className="flex items-center gap-2">
            <Play size={18} className="text-[var(--green)]" />
            <h2 className="text-base font-bold">
              Mẫu Demo Phòng họp Có sẵn (Explicit Demo Fixtures)
            </h2>
          </div>
          <p className="text-xs text-[var(--muted)]">
            Dữ liệu mẫu phòng họp chuẩn hóa từ FLEURS-vi để chạy demo nhanh 1 chạm
            ngay cả trong phòng yên tĩnh (chạy thật qua ZipEnhancer + Zipformer).
          </p>
          <div className="flex flex-wrap gap-2">
            {(status?.demo_samples ?? []).length === 0 ? (
              <span className="text-xs text-[var(--muted)]">
                Chưa có tệp mẫu trong artifacts/meeting-audio-benchmark/audio/.
              </span>
            ) : (
              status?.demo_samples.map((s) => (
                <button
                  key={s.key}
                  disabled={processing || recording}
                  title={s.description}
                  onClick={() => void handleRunDemo(s.key)}
                >
                  <Volume2 size={15} />
                  {s.label}
                </button>
              ))
            )}
          </div>
        </div>
      </section>

      {/* Processing Indicator */}
      {processing && (
        <section className="panel flex items-center gap-3" role="status">
          <LoaderCircle size={20} className="spin text-[var(--green)]" />
          <div>
            <strong>Đang xử lý âm thanh bằng ZipEnhancer ONNX &amp; Zipformer CPU...</strong>
            <p className="text-xs text-[var(--muted)]">
              Quá trình chạy hoàn toàn ngoại tuyến trên máy chủ cục bộ (thường mất 3–15 giây tùy độ dài đoạn thu).
            </p>
          </div>
        </section>
      )}

      {/* Section 3: A/B Result Comparison */}
      {result && (
        <section className="panel space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-bold">
              3. Kết quả Đối chứng Trước – Sau ({result.filename})
            </h2>
            <span className="rounded-full bg-[var(--mint)] px-3 py-1 text-xs font-semibold text-[var(--green)]">
              Thời lượng: {fmt(result.duration_s, 1)}s · Xử lý: {fmt(result.processing_seconds, 2)}s
              {result.source_kind === "demo_fixture" ? " · Mẫu Demo" : ""}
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
                Nhiễu nền (Noise Floor) ↓
              </div>
              <div className="mt-1 text-lg font-bold">
                {fmt(result.raw_metrics.noise_floor_dbfs, 1)} →{" "}
                {fmt(result.enhanced_metrics.noise_floor_dbfs, 1)} dBFS
              </div>
            </div>
            <div className="rounded-lg border border-[var(--line)] bg-[var(--paper)] p-3">
              <div className="text-xs font-semibold text-[var(--muted)]">
                Tỷ lệ lời nói bị nhỏ
              </div>
              <div className="mt-1 text-lg font-bold">
                {pct(result.raw_metrics.low_volume_speech_ratio)} →{" "}
                {pct(result.enhanced_metrics.low_volume_speech_ratio)}
              </div>
            </div>
            <div className="rounded-lg border border-[var(--line)] bg-[var(--paper)] p-3">
              <div className="text-xs font-semibold text-[var(--muted)]">
                Số cảnh báo phát hiện
              </div>
              <div className="mt-1 text-lg font-bold text-amber-700">
                {result.warnings.length} đoạn
              </div>
            </div>
          </div>

          {result.warnings.length > 0 && (
            <div className="space-y-1.5 rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-sm">
              <strong className="text-amber-900">
                Các đoạn nói bé / ở xa micro phát hiện trên timeline:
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
              <strong className="text-sm">Bản Gốc (Chưa xử lý)</strong>
              <audio
                controls
                className="w-full"
                src={`data:audio/wav;base64,${result.raw_wav_b64}`}
              />
              {runAsr && (
                <div className="rounded-md bg-[var(--paper)] p-3 text-sm">
                  <div className="mb-1 text-xs font-semibold text-[var(--muted)]">
                    Zipformer-VI-30M (Bản gốc):
                  </div>
                  {result.raw_transcript || <em>(Không nhận dạng được lời nói)</em>}
                </div>
              )}
            </div>

            <div className="space-y-2 rounded-lg border border-emerald-300 bg-emerald-50/30 p-3">
              <strong className="text-sm text-emerald-900">
                Sau xử lý ({result.mode})
              </strong>
              <audio
                controls
                className="w-full"
                src={`data:audio/wav;base64,${result.enhanced_wav_b64}`}
              />
              {runAsr && (
                <div className="rounded-md bg-white p-3 text-sm">
                  <div className="mb-1 text-xs font-semibold text-emerald-800">
                    Zipformer-VI-30M (Sau tăng cường):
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

      {/* Section 4: Verified FLEURS-vi Benchmark Summary */}
      {benchmark?.available && benchmark.corpus && (
        <section className="panel space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-bold">
                4. Số liệu Thực nghiệm Chuẩn hóa ({benchmark.corpus.utterances_count}{" "}
                câu {benchmark.corpus.source})
              </h2>
              <p className="text-xs text-[var(--muted)]">
                Clean Studio Baseline: Offline Zipformer WER ={" "}
                {pct(benchmark.corpus.clean_baseline_offline_wer)} ·{" "}
                {benchmark.meeting_multiturn?.sessions_count ?? 5} phiên họp đa
                người nói (SNR{" "}
                {fmt(benchmark.meeting_multiturn?.raw_mean_snr_db ?? 0, 1)} →{" "}
                {fmt(benchmark.meeting_multiturn?.enhanced_mean_snr_db ?? 0, 1)}{" "}
                dB, Recall cảnh báo{" "}
                {pct(
                  benchmark.meeting_multiturn?.warning_detector.window_recall ??
                    0,
                )}
                , Báo sai im lặng{" "}
                {pct(
                  benchmark.meeting_multiturn?.warning_detector
                    .silence_false_alarm_rate ?? 0,
                )}
                )
              </p>
            </div>
            <button onClick={() => setShowBenchmark((v) => !v)}>
              {showBenchmark ? "Ẩn bảng đối chứng" : "Xem bảng đối chứng 0.5m / 2m / 4m"}
            </button>
          </div>

          {showBenchmark && benchmark.distances && benchmark.per_distance && (
            <div className="space-y-4 overflow-x-auto">
              {benchmark.distances.map(([dk, dl]) => (
                <div key={dk}>
                  <h3 className="mb-1 text-sm font-bold">{dl}</h3>
                  <table className="w-full border-collapse text-xs">
                    <thead>
                      <tr className="bg-[var(--paper)] text-left">
                        <th className="border border-[var(--line)] p-2">Cấu hình</th>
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
                              mk === "zipenhancer_plus_agc" ? "bg-emerald-50 font-semibold" : ""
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
        </section>
      )}
    </div>
  );
}

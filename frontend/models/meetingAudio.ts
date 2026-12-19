import { api } from "@/lib/http";

export type EnhancementMode =
  | "raw"
  | "agc_only"
  | "zipenhancer_only"
  | "zipenhancer_plus_agc";

export type WarningSeverity = "ok" | "warning" | "critical";

export type MeetingDemoSample = {
  key: string;
  label: string;
  description: string;
  filename: string;
};

export type MeetingAudioStatus = {
  ok: boolean;
  zipenhancer_ready: boolean;
  zipformer_ready: boolean;
  benchmark_available: boolean;
  modes: { id: EnhancementMode; label: string }[];
  demo_samples: MeetingDemoSample[];
};

export type LiveMonitorMetrics = {
  rms_dbfs: number;
  snr_db: number;
  relative_drop_db: number;
  is_speech: boolean;
  severity: WarningSeverity;
  alert_message: string | null;
  near_ref_dbfs: number;
};

export type WarningSpan = {
  start_s: number;
  end_s: number;
  severity: WarningSeverity;
  mean_dbfs: number;
  mean_snr_db: number;
  max_relative_drop_db: number;
  message: string;
};

export type LevelMetrics = {
  mean_snr_db: number;
  noise_floor_dbfs: number;
  near_speaker_ref_dbfs: number;
  loudness_disparity_db: number;
  low_volume_speech_ratio: number;
};

export type MeetingProcessResult = {
  filename: string;
  source_kind: "upload" | "live_mic" | "demo_fixture";
  mode: EnhancementMode;
  duration_s: number;
  processing_seconds: number;
  asr_seconds: number;
  saved_recording: string | null;
  raw_metrics: LevelMetrics;
  enhanced_metrics: LevelMetrics;
  warnings: WarningSpan[];
  raw_transcript: string;
  enhanced_transcript: string;
  raw_wav_b64: string;
  enhanced_wav_b64: string;
};

export type DistanceModeMetric = {
  label: string;
  n_utterances: number;
  n_streaming: number;
  pesq_mos: number;
  pesq_std: number;
  stoi: number;
  stoi_std: number;
  si_sdr_db: number;
  si_sdr_std: number;
  active_speech_dbfs: number;
  zipformer_offline_wer: number;
  zipformer_streaming_wer: number;
};

export type BenchmarkSummary = {
  available: boolean;
  corpus?: {
    source: string;
    utterances_count: number;
    total_duration_s: number;
    clean_baseline_offline_wer: number;
    clean_baseline_streaming_wer: number;
  };
  distances?: [string, string][];
  modes?: [string, string][];
  per_distance?: Record<string, Record<string, DistanceModeMetric>>;
  meeting_multiturn?: {
    sessions_count: number;
    total_duration_s: number;
    raw_mean_snr_db: number;
    enhanced_mean_snr_db: number;
    warning_detector: {
      window_precision: number;
      window_recall: number;
      window_f1: number;
      turn_recall: number;
      silence_false_alarm_rate: number;
      mean_detection_latency_ms: number | null;
    };
  };
};

export const meetingAudioModel = {
  status: () => api<MeetingAudioStatus>("/meeting-audio/status"),
  benchmark: () => api<BenchmarkSummary>("/meeting-audio/benchmark"),
  monitorChunk: (session_id: string, pcm16k_b64: string) =>
    api<LiveMonitorMetrics>("/meeting-audio/monitor", {
      method: "POST",
      body: JSON.stringify({ session_id, pcm16k_b64 }),
    }),
  resetMonitor: (sessionId: string) =>
    api<{ ok: boolean }>(
      `/meeting-audio/monitor/${encodeURIComponent(sessionId)}/reset`,
      { method: "POST" },
    ),
  processWav: (
    file: File | Blob,
    filename: string,
    mode: EnhancementMode,
    runAsr: boolean,
    saveRecording: boolean,
    sourceKind: "upload" | "live_mic" = "upload",
  ) => {
    const form = new FormData();
    form.append("file", file, filename);
    form.append("mode", mode);
    form.append("run_asr", String(runAsr));
    form.append("save_recording", String(saveRecording));
    form.append("source_kind", sourceKind);
    return api<MeetingProcessResult>("/meeting-audio/process", {
      method: "POST",
      body: form,
    });
  },
  processDemoSample: (
    sample_key: string,
    mode: EnhancementMode,
    run_asr: boolean,
  ) =>
    api<MeetingProcessResult>("/meeting-audio/demo-sample", {
      method: "POST",
      body: JSON.stringify({ sample_key, mode, run_asr }),
    }),
};

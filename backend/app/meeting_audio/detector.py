"""Real-time streaming (250ms) and batch timeline detector for Low-Volume / Far-Field meeting speakers."""
import math
import numpy as np

from .domain import AcousticWindowMetrics, MeetingDiagnostics, WarningSeverity, WarningSpan

SAMPLE_RATE = 16000


class StreamingVolumeMonitor:
    """
    Stateful 250ms window monitor suitable for both live microphone streaming and file timeline analysis.
    Uses 300-2800 Hz formant-band minimum-statistics noise tracking + sub-frame speech persistence
    so quiet far-field speakers (-39 dBFS) are reliably caught while silent pauses & keyboard clicks
    never trigger false alarms.
    """

    def __init__(
        self,
        sample_rate: int = SAMPLE_RATE,
        window_ms: int = 250,
        initial_noise_dbfs: float = -45.0,
        default_near_ref_dbfs: float = -18.5,
        adaptive_mic_calibration: bool = False,
    ):
        self.sample_rate = sample_rate
        self.window_samples = int(round(sample_rate * window_ms / 1000.0))
        self.noise_floor_dbfs = initial_noise_dbfs
        self._broad_noise_energy = 10.0 ** (initial_noise_dbfs / 10.0)
        # In HVAC/office ambient noise, 300-2800 Hz band holds ~22% of total broadband noise power
        self._band_noise_energy = self._broad_noise_energy * 0.22
        self._near_speech_history: list[float] = []
        self.default_near_ref_dbfs = default_near_ref_dbfs
        self.adaptive_mic_calibration = adaptive_mic_calibration
        self._cursor_s = 0.0
        self._initialized_floor = False

    @property
    def near_speaker_ref_dbfs(self) -> float:
        min_ref = -34.0 if self.adaptive_mic_calibration else -24.0
        if len(self._near_speech_history) >= (1 if self.adaptive_mic_calibration else 2):
            est = float(np.percentile(self._near_speech_history[-80:], 85))
            return float(np.clip(est, min_ref, -13.0))
        return -28.0 if self.adaptive_mic_calibration else self.default_near_ref_dbfs

    def process_window(self, chunk: np.ndarray, start_s: float | None = None) -> AcousticWindowMetrics:
        x = np.asarray(chunk, dtype=np.float64)
        dur = x.size / self.sample_rate if x.size > 0 else 0.0
        w_start = self._cursor_s if start_s is None else start_s
        w_end = w_start + dur
        self._cursor_s = w_end

        if x.size < 160:
            return AcousticWindowMetrics(
                start_s=round(w_start, 3),
                end_s=round(w_end, 3),
                is_speech=False,
                rms_dbfs=-90.0,
                noise_floor_dbfs=round(self.noise_floor_dbfs, 2),
                snr_db=0.0,
                relative_drop_db=0.0,
                high_freq_ratio=0.0,
                severity='ok',
                reason='Khoảng lặng',
            )

        broad_energy = float(np.mean(x ** 2) + 1e-12)
        rms_dbfs = 10.0 * math.log10(broad_energy)

        # Compute Parseval-exact FFT power spectrum across 50ms sub-frames (sum(psd) == mean(subs**2))
        sub_len = max(160, self.sample_rate // 20)
        n_subs = max(1, x.size // sub_len)
        subs = x[:n_subs * sub_len].reshape(n_subs, sub_len)
        win = np.hanning(sub_len)[None, :]
        win_norm = float(np.mean(win ** 2))
        spec = np.fft.rfft(subs * win, axis=1)
        psd = (2.0 * (np.abs(spec) ** 2)) / ((sub_len ** 2) * max(win_norm, 1e-6))
        psd[:, 0] *= 0.5
        if sub_len % 2 == 0:
            psd[:, -1] *= 0.5
        freqs = np.fft.rfftfreq(sub_len, d=1.0 / self.sample_rate)

        voice_mask = (freqs >= 300.0) & (freqs <= 2800.0)
        hf_mask = (freqs > 2800.0) & (freqs <= 6500.0)

        sub_voice_e = np.sum(psd[:, voice_mask], axis=1) + 1e-12
        sub_hf_e = np.sum(psd[:, hf_mask], axis=1) + 1e-12
        voice_energy = float(np.median(sub_voice_e))
        hf_ratio = float(np.median(sub_hf_e) / max(voice_energy, 1e-12))

        # Spectral flatness inside voice band (voiced speech has harmonic formants -> lower flatness)
        v_pow = np.mean(psd[:, voice_mask], axis=0) + 1e-15
        geom_mean = float(np.exp(np.mean(np.log(v_pow))))
        arith_mean = float(np.mean(v_pow))
        flatness = geom_mean / max(arith_mean, 1e-15)

        if not self._initialized_floor:
            if rms_dbfs < -38.0 and flatness > 0.30:
                self._band_noise_energy = voice_energy
                self._broad_noise_energy = broad_energy
            self._initialized_floor = True

        band_snr_db = 10.0 * math.log10(max(voice_energy, 1e-12) / max(self._band_noise_energy, 1e-12))
        # Require >=60% of 50ms sub-frames to exceed voice-band noise floor by +4.5 dB (2.8x power)
        active_subs = int(np.sum(sub_voice_e > self._band_noise_energy * 2.8))
        min_active_subs = max(2, (n_subs * 3) // 5)

        is_speech = bool(
            active_subs >= min_active_subs
            and rms_dbfs > -58.0
            and (band_snr_db >= 5.2 or (band_snr_db >= 3.8 and flatness < 0.30))
        )

        if not is_speech:
            # Update noise floor smoothly on non-speech frames
            alpha = 0.25 if broad_energy < self._broad_noise_energy else 0.06
            self._broad_noise_energy = (1.0 - alpha) * self._broad_noise_energy + alpha * broad_energy
            self._band_noise_energy = (1.0 - alpha) * self._band_noise_energy + alpha * voice_energy
            self.noise_floor_dbfs = 10.0 * math.log10(max(self._broad_noise_energy, 1e-12))
            return AcousticWindowMetrics(
                start_s=round(w_start, 3),
                end_s=round(w_end, 3),
                is_speech=False,
                rms_dbfs=round(rms_dbfs, 2),
                noise_floor_dbfs=round(self.noise_floor_dbfs, 2),
                snr_db=0.0,
                relative_drop_db=0.0,
                high_freq_ratio=round(hf_ratio, 4),
                severity='ok',
                reason='Khoảng lặng / Không có tiếng nói',
            )

        # Estimate clean speech energy by subtracting tracked noise power
        speech_clean_e = max(broad_energy - self._broad_noise_energy * 0.85, broad_energy * 0.15)
        speech_dbfs = 10.0 * math.log10(max(speech_clean_e, 1e-12))
        snr_db = speech_dbfs - self.noise_floor_dbfs

        # Update near-speaker reference only on clear, strong speech turns
        min_calib_db = -36.0 if self.adaptive_mic_calibration else -27.0
        if snr_db >= 13.0 and speech_dbfs >= min_calib_db:
            self._near_speech_history.append(speech_dbfs)

        ref_db = self.near_speaker_ref_dbfs
        rel_drop = max(0.0, ref_db - speech_dbfs)

        crit_db = -44.0 if self.adaptive_mic_calibration else -34.0
        warn_db = -38.0 if self.adaptive_mic_calibration else -26.5
        crit_drop = 14.0 if self.adaptive_mic_calibration else 15.5
        warn_drop = 8.0 if self.adaptive_mic_calibration else 8.5

        if speech_dbfs < crit_db or rel_drop >= crit_drop or snr_db < 6.5:
            severity: WarningSeverity = 'critical'
            far_tag = ' & suy hao âm cao (ở xa micro)' if hf_ratio < 0.085 else ''
            reason = (
                f'Nói quá nhỏ / ở xa micro ({speech_dbfs:.1f} dBFS, tụt {rel_drop:.1f} dB so với người gần, '
                f'SNR {snr_db:.1f} dB{far_tag}) — nguy cơ mất chữ cao!'
            )
        elif speech_dbfs < warn_db or rel_drop >= warn_drop or snr_db < 11.5:
            severity = 'warning'
            reason = (
                f'Âm lượng hơi nhỏ / ngồi cách micro ({speech_dbfs:.1f} dBFS, tụt {rel_drop:.1f} dB, '
                f'SNR {snr_db:.1f} dB) — cần tự động bù âm.'
            )
        else:
            severity = 'ok'
            reason = f'Tín hiệu rõ nét gần micro ({speech_dbfs:.1f} dBFS, SNR {snr_db:.1f} dB).'

        return AcousticWindowMetrics(
            start_s=round(w_start, 3),
            end_s=round(w_end, 3),
            is_speech=True,
            rms_dbfs=round(speech_dbfs, 2),
            noise_floor_dbfs=round(self.noise_floor_dbfs, 2),
            snr_db=round(snr_db, 2),
            relative_drop_db=round(rel_drop, 2),
            high_freq_ratio=round(hf_ratio, 4),
            severity=severity,
            reason=reason,
        )


def analyze_meeting_levels(
    pcm_16k: np.ndarray,
    sample_rate: int = SAMPLE_RATE,
    window_ms: int = 250,
    min_warning_duration_s: float = 0.50,
) -> MeetingDiagnostics:
    """
    Two-pass batch diagnostics (Pass 1 learns meeting noise floor & near-field speaker reference;
    Pass 2 emits calibrated timeline & merged WarningSpans with hysteresis).
    """
    x = np.asarray(pcm_16k, dtype=np.float32)
    win_len = int(round(sample_rate * window_ms / 1000.0))
    total_dur = round(x.size / sample_rate, 3)
    if x.size == 0:
        return MeetingDiagnostics(
            duration_s=0.0,
            speech_active_s=0.0,
            near_speaker_ref_dbfs=-18.5,
            min_speech_dbfs=-90.0,
            loudness_disparity_db=0.0,
            mean_snr_db=0.0,
            low_volume_speech_ratio=0.0,
            overall_severity='ok',
        )

    # Pass 1: Calibrate meeting-wide ambient noise floor & brightest near-field speaker level
    cal_mon = StreamingVolumeMonitor(sample_rate=sample_rate, window_ms=window_ms)
    p1_windows = []
    for pos in range(0, x.size, win_len):
        chunk = x[pos:pos + win_len]
        if chunk.size < win_len // 2:
            break
        p1_windows.append(cal_mon.process_window(chunk, start_s=pos / sample_rate))

    non_speech_dbs = [w.rms_dbfs for w in p1_windows if not w.is_speech and w.rms_dbfs > -85.0]
    speech_dbs = [w.rms_dbfs for w in p1_windows if w.is_speech]
    init_noise = float(np.percentile(non_speech_dbs, 25)) if non_speech_dbs else cal_mon.noise_floor_dbfs
    near_ref = (
        float(np.clip(np.percentile(speech_dbs, 88), -23.0, -13.0))
        if len(speech_dbs) >= 3 and max(speech_dbs) >= -25.5
        else -18.5
    )

    # Pass 2: Score every 250ms window using calibrated noise floor & near-speaker reference
    mon = StreamingVolumeMonitor(
        sample_rate=sample_rate,
        window_ms=window_ms,
        initial_noise_dbfs=init_noise,
        default_near_ref_dbfs=near_ref,
    )
    mon._initialized_floor = True
    timeline: list[AcousticWindowMetrics] = []
    for pos in range(0, x.size, win_len):
        chunk = x[pos:pos + win_len]
        if chunk.size < win_len // 2:
            break
        timeline.append(mon.process_window(chunk, start_s=pos / sample_rate))

    # Merge consecutive/bridged (<0.5s gap) warning/critical speech windows into WarningSpans
    spans: list[WarningSpan] = []
    cur_group: list[AcousticWindowMetrics] = []

    def flush_group(grp: list[AcousticWindowMetrics]):
        if not grp:
            return
        speech_only = [g for g in grp if g.is_speech and g.severity in ('warning', 'critical')]
        if not speech_only:
            return
        span_start = speech_only[0].start_s
        span_end = speech_only[-1].end_s
        if (span_end - span_start) < min_warning_duration_s:
            return
        crit_cnt = sum(1 for g in speech_only if g.severity == 'critical')
        sev: WarningSeverity = 'critical' if crit_cnt >= max(1, len(speech_only) // 3) else 'warning'
        m_db = round(float(np.mean([g.rms_dbfs for g in speech_only])), 2)
        m_snr = round(float(np.mean([g.snr_db for g in speech_only])), 2)
        max_drop = round(float(np.max([g.relative_drop_db for g in speech_only])), 2)
        label = 'NGHIÊM TRỌNG (Quá nhỏ / Ở xa micro)' if sev == 'critical' else 'CẢNH BÁO (Âm lượng nhỏ)'
        msg = f'{label}: {span_start:.2f}s–{span_end:.2f}s | Âm lượng TB {m_db:.1f} dBFS (tụt tối đa {max_drop:.1f} dB), SNR {m_snr:.1f} dB'
        spans.append(WarningSpan(
            start_s=span_start,
            end_s=span_end,
            severity=sev,
            mean_dbfs=m_db,
            mean_snr_db=m_snr,
            max_relative_drop_db=max_drop,
            message=msg,
        ))

    silent_gap_count = 0
    for w in timeline:
        if w.is_speech and w.severity in ('warning', 'critical'):
            cur_group.append(w)
            silent_gap_count = 0
        elif not w.is_speech and cur_group and silent_gap_count < 2:
            cur_group.append(w)
            silent_gap_count += 1
        else:
            flush_group(cur_group)
            cur_group = []
            silent_gap_count = 0
    flush_group(cur_group)

    active_wins = [w for w in timeline if w.is_speech]
    win_dur_s = window_ms / 1000.0
    speech_s = round(len(active_wins) * win_dur_s, 3)
    if active_wins:
        dbs = [w.rms_dbfs for w in active_wins]
        p90 = float(np.percentile(dbs, 90))
        p10 = float(np.percentile(dbs, 10))
        disparity = round(max(0.0, p90 - p10), 2)
        min_db = round(float(min(dbs)), 2)
        mean_snr = round(float(np.mean([w.snr_db for w in active_wins])), 2)
        low_cnt = sum(1 for w in active_wins if w.severity in ('warning', 'critical'))
        low_ratio = round(low_cnt / len(active_wins), 4)
    else:
        disparity = 0.0
        min_db = -90.0
        mean_snr = 0.0
        low_ratio = 0.0

    if any(s.severity == 'critical' for s in spans):
        overall: WarningSeverity = 'critical'
    elif spans:
        overall = 'warning'
    else:
        overall = 'ok'

    return MeetingDiagnostics(
        duration_s=total_dur,
        speech_active_s=speech_s,
        near_speaker_ref_dbfs=round(near_ref, 2),
        min_speech_dbfs=min_db,
        loudness_disparity_db=disparity,
        mean_snr_db=mean_snr,
        low_volume_speech_ratio=low_ratio,
        overall_severity=overall,
        warnings=spans,
        timeline=timeline,
    )

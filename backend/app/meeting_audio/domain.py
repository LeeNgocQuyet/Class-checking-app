from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

import numpy as np


WarningSeverity = Literal['ok', 'warning', 'critical']
DistanceProfile = Literal['near_0.5m', 'mid_2.0m', 'far_4.0m']
EnhancementMode = Literal['raw', 'agc_only', 'zipenhancer_only', 'zipenhancer_plus_agc']


@dataclass
class AcousticWindowMetrics:
    start_s: float
    end_s: float
    is_speech: bool
    rms_dbfs: float
    noise_floor_dbfs: float
    snr_db: float
    relative_drop_db: float
    high_freq_ratio: float
    severity: WarningSeverity
    reason: str


@dataclass
class WarningSpan:
    start_s: float
    end_s: float
    severity: WarningSeverity
    mean_dbfs: float
    mean_snr_db: float
    max_relative_drop_db: float
    message: str


@dataclass
class MeetingDiagnostics:
    duration_s: float
    speech_active_s: float
    near_speaker_ref_dbfs: float
    min_speech_dbfs: float
    loudness_disparity_db: float
    mean_snr_db: float
    low_volume_speech_ratio: float
    overall_severity: WarningSeverity
    warnings: list[WarningSpan] = field(default_factory=list)
    timeline: list[AcousticWindowMetrics] = field(default_factory=list)


@dataclass
class SimulatedMeetingSample:
    sample_id: str
    distance_profile: DistanceProfile
    distance_meters: float
    rt60_s: float
    target_snr_db: float
    direct_delay_samples: int
    clean_aligned_16k: np.ndarray
    noisy_16k: np.ndarray
    reference_text: str


@dataclass
class MultiTurnMeetingTurn:
    turn_index: int
    start_s: float
    end_s: float
    distance_profile: DistanceProfile
    is_far_or_quiet: bool
    reference_text: str


@dataclass
class SimulatedMultiTurnMeeting:
    meeting_id: str
    sample_rate: int
    clean_aligned_16k: np.ndarray
    noisy_16k: np.ndarray
    turns: list[MultiTurnMeetingTurn]
    full_reference_text: str


class SpeechEnhancer(Protocol):
    identity: dict

    def enhance(self, pcm_16k: np.ndarray) -> np.ndarray: ...


class MeetingAsrRecognizer(Protocol):
    identity: dict

    def transcribe_pcm(self, pcm_16k: np.ndarray, sample_rate: int = 16000) -> dict: ...

    def transcribe_file(self, wav_path: Path) -> dict: ...

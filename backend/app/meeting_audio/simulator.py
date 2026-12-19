"""Physical shoebox conference-room acoustic simulator (Image-Source Method) for Near/Mid/Far-Field meeting audio."""
import math
import numpy as np
from scipy import signal

from .domain import (
    DistanceProfile,
    MultiTurnMeetingTurn,
    SimulatedMeetingSample,
    SimulatedMultiTurnMeeting,
)

SAMPLE_RATE = 16000
SOUND_SPEED = 343.0

DISTANCE_CONFIGS: dict[DistanceProfile, dict] = {
    'near_0.5m': {
        'speaker_pos': (3.0, 1.50, 1.25),
        'rt60_s': 0.32,
        'speech_target_dbfs': -18.5,
        'noise_floor_dbfs': -44.0,
        'hf_cutoff_hz': None,
    },
    'mid_2.0m': {
        'speaker_pos': (1.75, 2.65, 1.25),
        'rt60_s': 0.45,
        'speech_target_dbfs': -29.5,
        'noise_floor_dbfs': -42.5,
        'hf_cutoff_hz': 4800.0,
    },
    'far_4.0m': {
        'speaker_pos': (0.85, 4.45, 1.25),
        'rt60_s': 0.55,
        'speech_target_dbfs': -39.0,
        'noise_floor_dbfs': -42.5,
        'hf_cutoff_hz': 2900.0,
    },
}

ROOM_DIMS = (6.0, 5.0, 3.0)
MIC_POS = (3.0, 1.00, 0.85)


def active_rms_dbfs(pcm: np.ndarray, frame_len: int = 400) -> float:
    x = np.asarray(pcm, dtype=np.float64)
    if x.size == 0:
        return -90.0
    n_frames = max(1, x.size // frame_len)
    trimmed = x[:n_frames * frame_len].reshape(n_frames, frame_len)
    frame_rms = np.sqrt(np.mean(trimmed ** 2, axis=1) + 1e-12)
    peak_ref = np.percentile(frame_rms, 90)
    speech_frames = frame_rms[frame_rms >= max(1e-5, peak_ref * 0.22)]
    if speech_frames.size == 0:
        rms = float(np.sqrt(np.mean(x ** 2) + 1e-12))
    else:
        rms = float(np.sqrt(np.mean(speech_frames ** 2) + 1e-12))
    return float(20.0 * math.log10(max(rms, 1e-6)))


def scale_to_active_dbfs(pcm: np.ndarray, target_dbfs: float) -> np.ndarray:
    cur_db = active_rms_dbfs(pcm)
    gain = 10.0 ** ((target_dbfs - cur_db) / 20.0)
    return (np.asarray(pcm, dtype=np.float32) * gain).astype(np.float32)


def compute_shoebox_rir(
    room_dims: tuple[float, float, float] = ROOM_DIMS,
    source_pos: tuple[float, float, float] = (3.0, 1.5, 1.25),
    mic_pos: tuple[float, float, float] = MIC_POS,
    rt60_s: float = 0.45,
    sample_rate: int = SAMPLE_RATE,
    max_order: int = 9,
) -> tuple[np.ndarray, int, float]:
    """
    Vectorized 3D Image-Source Method (Allen & Berkley, JASA 1979) generating a physical
    room impulse response with exact 1/r spherical attenuation and Sabine wall reflection decay.
    Returns (rir, direct_delay_samples, direct_distance_meters).
    """
    lx, ly, lz = room_dims
    sx, sy, sz = source_pos
    mx, my, mz = mic_pos

    volume = lx * ly * lz
    surface = 2.0 * (lx * ly + ly * lz + lx * lz)
    alpha = min(0.92, max(0.08, 0.161 * volume / (surface * max(0.15, rt60_s))))
    refl = math.sqrt(max(0.01, 1.0 - alpha))

    orders = np.arange(-max_order, max_order + 1, dtype=np.int32)
    nx, ny, nz = np.meshgrid(orders, orders, orders, indexing='ij')
    nx = nx.ravel()
    ny = ny.ravel()
    nz = nz.ravel()

    # Mirror source coordinates across walls: even/odd parity
    img_x = nx * lx + np.where(nx % 2 == 0, sx, lx - sx)
    img_y = ny * ly + np.where(ny % 2 == 0, sy, ly - sy)
    img_z = nz * lz + np.where(nz % 2 == 0, sz, lz - sz)

    dists = np.sqrt((img_x - mx) ** 2 + (img_y - my) ** 2 + (img_z - mz) ** 2)
    bounces = np.abs(nx) + np.abs(ny) + np.abs(nz)

    direct_idx = int(np.argmin(bounces))
    direct_dist = float(dists[direct_idx])
    direct_delay = int(round((direct_dist / SOUND_SPEED) * sample_rate))

    rir_len = int(min(sample_rate * max(rt60_s * 1.15, 0.25), sample_rate * 1.0)) + direct_delay + 16
    delays = np.round((dists / SOUND_SPEED) * sample_rate).astype(np.int32)
    valid = delays < rir_len
    delays = delays[valid]
    bounces_v = bounces[valid]
    dists_v = np.maximum(dists[valid], 0.15)

    # Normalize relative to 1m free-field reference so direct path preserves physical 1/d attenuation
    amps = ((refl ** bounces_v) / dists_v).astype(np.float64)
    # Alternate phase slightly on odd reflections to prevent unnatural DC accumulation
    signs = np.where(bounces_v % 2 == 0, 1.0, -0.85)
    rir = np.zeros(rir_len, dtype=np.float64)
    np.add.at(rir, delays, amps * signs)
    return rir.astype(np.float32), direct_delay, round(direct_dist, 3)


def generate_meeting_room_noise(num_samples: int, noise_dbfs: float, rng: np.random.Generator) -> np.ndarray:
    """Realistic conference room noise: HVAC pink airflow + 50/100Hz fan hum + subtle typing clicks."""
    white = rng.standard_normal(num_samples).astype(np.float32)
    # Shape white noise into low-heavy HVAC room rumble (1st-order lowpass around 900 Hz)
    b, a = signal.butter(2, 950.0 / (SAMPLE_RATE * 0.5), btype='low')
    hvac = signal.lfilter(b, a, white).astype(np.float32)
    noise = 0.78 * hvac + 0.22 * white

    t = np.arange(num_samples, dtype=np.float32) / SAMPLE_RATE
    hum = 0.15 * np.sin(2.0 * math.pi * 50.0 * t) + 0.08 * np.sin(2.0 * math.pi * 100.0 * t)
    noise = noise + hum.astype(np.float32)

    # Occasional subtle distant keyboard tap transients
    n_clicks = max(1, num_samples // (SAMPLE_RATE * 2))
    for _ in range(n_clicks):
        pos = int(rng.integers(0, max(1, num_samples - 320)))
        env = np.exp(-np.linspace(0.0, 7.0, 240, dtype=np.float32))
        click = rng.standard_normal(240).astype(np.float32) * env * 0.35
        noise[pos:pos + 240] += click

    cur_rms = float(np.sqrt(np.mean(noise.astype(np.float64) ** 2) + 1e-12))
    target_rms = 10.0 ** (noise_dbfs / 20.0)
    return (noise * (target_rms / cur_rms)).astype(np.float32)


def simulate_meeting_utterance(
    clean_16k: np.ndarray,
    distance_profile: DistanceProfile,
    sample_id: str,
    reference_text: str = '',
    seed: int = 42,
) -> SimulatedMeetingSample:
    cfg = DISTANCE_CONFIGS[distance_profile]
    rng = np.random.default_rng(seed)
    x_clean = scale_to_active_dbfs(np.asarray(clean_16k, dtype=np.float32), -18.5)
    n = x_clean.size

    rir, direct_delay, dist_m = compute_shoebox_rir(
        source_pos=cfg['speaker_pos'],
        rt60_s=cfg['rt60_s'],
    )
    reverberant = signal.fftconvolve(x_clean, rir, mode='full')[:n].astype(np.float32)

    # Apply zero-phase high-frequency air / off-axis head-shadow roll-off for mid & far speakers
    if cfg['hf_cutoff_hz'] is not None and n > 32:
        b_lp, a_lp = signal.butter(2, cfg['hf_cutoff_hz'] / (SAMPLE_RATE * 0.5), btype='low')
        reverberant = (0.72 * signal.filtfilt(b_lp, a_lp, reverberant) + 0.28 * reverberant).astype(np.float32)

    reverberant = scale_to_active_dbfs(reverberant, cfg['speech_target_dbfs'])
    ambient = generate_meeting_room_noise(n, cfg['noise_floor_dbfs'], rng)
    noisy = np.clip(reverberant + ambient, -0.99, 0.99).astype(np.float32)

    # IEEE DNS/REVERB early-speech target (direct path + <=35ms early reflections, zero ambient noise, -18.5 dBFS)
    early_end = min(rir.size, direct_delay + int(0.035 * SAMPLE_RATE))
    rir_early = rir[:early_end]
    aligned_clean = signal.fftconvolve(x_clean, rir_early, mode='full')[:n].astype(np.float32)
    aligned_clean = scale_to_active_dbfs(aligned_clean, -18.5)

    snr_est = round(cfg['speech_target_dbfs'] - cfg['noise_floor_dbfs'], 2)
    return SimulatedMeetingSample(
        sample_id=sample_id,
        distance_profile=distance_profile,
        distance_meters=dist_m,
        rt60_s=cfg['rt60_s'],
        target_snr_db=snr_est,
        direct_delay_samples=direct_delay,
        clean_aligned_16k=aligned_clean,
        noisy_16k=noisy,
        reference_text=reference_text,
    )


def synthesize_multi_speaker_meeting(
    utterances: list[tuple[np.ndarray, str, DistanceProfile]],
    meeting_id: str = 'meeting-01',
    pause_seconds: float = 0.65,
    seed: int = 100,
) -> SimulatedMultiTurnMeeting:
    """
    Concatenate multiple alternating Near (0.5m) / Mid (2.0m) / Far (4.0m) speaker turns
    with realistic inter-turn room-noise pauses to benchmark low-volume warnings & enhancement.
    """
    rng = np.random.default_rng(seed)
    pause_len = int(round(pause_seconds * SAMPLE_RATE))

    clean_chunks: list[np.ndarray] = []
    noisy_chunks: list[np.ndarray] = []
    turns: list[MultiTurnMeetingTurn] = []
    texts: list[str] = []

    cursor_samples = 0
    # Leading 0.5s ambient room noise so adaptive noise-floor tracker locks in immediately
    lead_len = SAMPLE_RATE // 2
    clean_chunks.append(np.zeros(lead_len, dtype=np.float32))
    noisy_chunks.append(generate_meeting_room_noise(lead_len, -43.0, rng))
    cursor_samples += lead_len

    for idx, (pcm, ref_txt, profile) in enumerate(utterances):
        sim = simulate_meeting_utterance(
            pcm,
            distance_profile=profile,
            sample_id=f'{meeting_id}-turn-{idx + 1}',
            reference_text=ref_txt,
            seed=seed + idx + 1,
        )
        start_s = round(cursor_samples / SAMPLE_RATE, 3)
        end_s = round((cursor_samples + sim.noisy_16k.size) / SAMPLE_RATE, 3)
        turns.append(MultiTurnMeetingTurn(
            turn_index=idx + 1,
            start_s=start_s,
            end_s=end_s,
            distance_profile=profile,
            is_far_or_quiet=(profile in ('mid_2.0m', 'far_4.0m')),
            reference_text=ref_txt,
        ))
        if ref_txt.strip():
            texts.append(ref_txt.strip())

        clean_chunks.append(sim.clean_aligned_16k)
        noisy_chunks.append(sim.noisy_16k)
        cursor_samples += sim.noisy_16k.size

        clean_chunks.append(np.zeros(pause_len, dtype=np.float32))
        noisy_chunks.append(generate_meeting_room_noise(pause_len, -43.0, rng))
        cursor_samples += pause_len

    return SimulatedMultiTurnMeeting(
        meeting_id=meeting_id,
        sample_rate=SAMPLE_RATE,
        clean_aligned_16k=np.concatenate(clean_chunks).astype(np.float32),
        noisy_16k=np.concatenate(noisy_chunks).astype(np.float32),
        turns=turns,
        full_reference_text=' '.join(texts),
    )

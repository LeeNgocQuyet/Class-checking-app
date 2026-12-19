"""Extract 30 pause-aligned (~26-30s) lecture audio clips across 3 courses (Calculus, DSA, Linear Algebra) for Dev/Test."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import wave

import imageio_ffmpeg
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.checkpoints import file_digest, fingerprint
from app.preprocessing.storage import write_json


def extract_wav_window(video_path: Path, rough_start: float, rough_duration: float, tmp_wav: Path) -> None:
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        exe, '-nostdin', '-y',
        '-ss', f'{max(0.0, rough_start):.3f}',
        '-t', f'{rough_duration:.3f}',
        '-i', str(video_path),
        '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le',
        str(tmp_wav),
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=180,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if res.returncode != 0 or not tmp_wav.is_file():
        raise RuntimeError(f'FFmpeg failed on {video_path.name} at {rough_start}s')


def get_media_duration(video_path: Path) -> float:
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    res = subprocess.run([exe, '-i', str(video_path)], capture_output=True, text=True,
                         encoding='utf-8', errors='replace', timeout=30,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    import re
    m = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', res.stderr)
    if not m:
        raise RuntimeError(f'Could not determine duration of {video_path}')
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def find_quietest_pause(samples_f32: np.ndarray, sr: int, min_offset_s: float, max_offset_s: float) -> int:
    start_idx = max(0, int(min_offset_s * sr))
    end_idx = min(len(samples_f32), int(max_offset_s * sr))
    pause_win = int(0.24 * sr)  # 240ms breath pause window
    hop = int(0.02 * sr)        # 20ms step
    if end_idx - start_idx <= pause_win:
        return (start_idx + end_idx) // 2
    best_pos = (start_idx + end_idx) // 2
    best_rms = float('inf')
    for pos in range(start_idx, end_idx - pause_win, hop):
        w = samples_f32[pos:pos + pause_win]
        rms = float(np.sqrt(np.mean(w * w) + 1e-12))
        if rms < best_rms:
            best_rms = rms
            best_pos = pos + (pause_win // 2)
    return best_pos


def main():
    out_dir = ROOT / 'artifacts' / 'benchmark-v3'
    audio_dir = out_dir / 'audio'
    ref_dir = out_dir / 'references'
    kaggle_dir = ROOT / 'data' / 'kaggle-multicourse-audio-v3'

    audio_dir.mkdir(parents=True, exist_ok=True)
    ref_dir.mkdir(parents=True, exist_ok=True)
    kaggle_dir.mkdir(parents=True, exist_ok=True)

    calc_vid = ROOT / 'data' / 'Giải-tích-1-Chương-2-Bài-1-Đạo-hàm-P2_002_720p.mp4'
    dsa_b7 = ROOT / 'data' / 'algorithmsAndDatastructure' / 'Cấu-trúc-dữ-liêu-và-giải-thuật-DSA-uet-buổi-7_002_720p.mp4'
    dsa_w10 = ROOT / 'data' / 'algorithmsAndDatastructure' / 'Cấu-trúc-dữ-liêu-và-giải-thuật-DSA-uet-tuần-10_002_720p.mp4'
    la_dir = ROOT / 'data' / 'linear-algebra'

    plan = [
        # Course 1: Calculus (4 new dev + 6 new test)
        ('calculus', 'dev', calc_vid, [180, 330, 480, 630]),
        ('calculus', 'test', calc_vid, [750, 840, 920, 990, 1050, 1105]),
        # Course 2: DSA (8 new held-out test clips at non-overlapping timestamps)
        ('dsa', 'test', dsa_b7, [1200, 2700, 4500, 5400]),
        ('dsa', 'test', dsa_w10, [1200, 2700, 4500, 5400]),
        # Course 3: Linear Algebra (4 dev + 8 held-out test across 6 distinct lecture videos)
        ('linear_algebra', 'dev', la_dir / '01 - Đại số tuyến tính - Chương 1. Bài 2. Số phức dạng lượng giác P1.mp4', [0.25, 0.65]),
        ('linear_algebra', 'dev', la_dir / '05 - Đại số tuyến tính - Chương 2. Bài 1. Ma trận.mp4', [0.25, 0.65]),
        ('linear_algebra', 'test', la_dir / '06 - Đại số tuyến tính - Chương 2. Bài 2. Định thức P1.mp4', [0.25, 0.65]),
        ('linear_algebra', 'test', la_dir / '12 - Đại số tuyến tính - Chương 2. Bài 5. Hệ phương trình tuyến tính P1.mp4', [0.25, 0.65]),
        ('linear_algebra', 'test', la_dir / '15 - Đại số tuyến tính - Chương 3. Bài 2. Độc lập, phụ thuộc tuyến tính.mp4', [0.25, 0.65]),
        ('linear_algebra', 'test', la_dir / '20 - Đại số tuyến tính - Chương 4. Bài 1. Ánh xạ tuyến tính P1.mp4', [0.25, 0.65]),
    ]

    sr = 16000
    tmp_wav = out_dir / '.tmp_window.wav'
    clips_manifest = []
    kaggle_clips = []

    for course, split, vid_path, anchors in plan:
        if not vid_path.is_file():
            raise FileNotFoundError(f'Missing video: {vid_path}')
        dur = get_media_duration(vid_path)
        vid_sha = file_digest(vid_path)

        for anchor in anchors:
            # Fractions (0 < anchor < 1) denote relative video position so any video length is safely handled
            center_start = (dur * anchor) if 0.0 < anchor < 1.0 else float(anchor)
            center_start = min(max(15.0, center_start), max(15.0, dur - 42.0))

            rough_start = max(0.0, center_start - 4.0)
            rough_len = min(40.0, dur - rough_start)
            extract_wav_window(vid_path, rough_start, rough_len, tmp_wav)

            with wave.open(str(tmp_wav), 'rb') as wf:
                raw_bytes = wf.readframes(wf.getnframes())
            pcm_i16 = np.frombuffer(raw_bytes, dtype=np.int16)
            f32 = pcm_i16.astype(np.float32) / 32768.0

            # Snap start to quietest breath pause in [1.0s, 6.5s] of window
            s_frame = find_quietest_pause(f32, sr, 1.0, 6.5)
            # Snap end to quietest breath pause 24s to 31s after s_frame
            s_sec = s_frame / sr
            e_frame = find_quietest_pause(f32, sr, s_sec + 24.0, min(len(f32) / sr - 0.3, s_sec + 31.0))
            if e_frame <= s_frame + int(15.0 * sr):
                e_frame = min(len(pcm_i16), s_frame + int(26.0 * sr))

            sliced_pcm = pcm_i16[s_frame:e_frame].tobytes()
            clip_num = len(clips_manifest) + 1
            clip_code = f'mc-{clip_num:02d}'
            wav_name = f'{clip_code}.wav'
            wav_out = audio_dir / wav_name

            with wave.open(str(wav_out), 'wb') as out_wf:
                out_wf.setnchannels(1)
                out_wf.setsampwidth(2)
                out_wf.setframerate(sr)
                out_wf.writeframes(sliced_pcm)

            # Preserve any existing human text if script is re-run
            ref_file = ref_dir / f'{clip_code}.txt'
            if not ref_file.exists():
                ref_file.write_text('', encoding='utf-8')

            actual_start = round(rough_start + s_frame / sr, 3)
            actual_end = round(rough_start + e_frame / sr, 3)
            actual_dur = round((e_frame - s_frame) / sr, 3)
            wav_sha = file_digest(wav_out)
            pcm_sha = hashlib.sha256(sliced_pcm).hexdigest()

            # Copy audio-only WAV to Kaggle upload staging folder
            (kaggle_dir / wav_name).write_bytes(wav_out.read_bytes())

            clip_id = 'mc-' + fingerprint({'video_sha256': vid_sha, 'start': actual_start, 'end': actual_end})[:24]
            rec = {
                'clip_index': clip_num,
                'clip_code': clip_code,
                'id': clip_id,
                'course': course,
                'split': split,
                'file': f'audio/{wav_name}',
                'kaggle_file': wav_name,
                'reference_file': f'references/{clip_code}.txt',
                'source_file': vid_path.name,
                'source_sha256': vid_sha,
                'start_seconds': actual_start,
                'end_seconds': actual_end,
                'audio_seconds': actual_dur,
                'audio_sha256': wav_sha,
                'pcm_sha256': pcm_sha,
                'reference_status': 'pending',
            }
            clips_manifest.append(rec)
            kaggle_clips.append({
                'clip_index': clip_num,
                'clip_code': clip_code,
                'id': clip_id,
                'course': course,
                'split': split,
                'file': wav_name,
                'source_file': vid_path.name,
                'start_seconds': actual_start,
                'end_seconds': actual_end,
                'audio_seconds': actual_dur,
                'audio_sha256': wav_sha,
                'pcm_sha256': pcm_sha,
            })
            print(f"[{clip_num:02d}/30] {course:<15} | {split:<4} | {vid_path.name[:42]:<42} | {actual_start:7.2f}s - {actual_end:7.2f}s ({actual_dur:5.2f}s)")

    tmp_wav.unlink(missing_ok=True)

    write_json(out_dir / 'manifest.json', {
        'version': 3,
        'sample_rate': sr,
        'channels': 1,
        'sample_width': 2,
        'selection_method': 'stratified_pause_aligned_vad',
        'total_new_clips': len(clips_manifest),
        'total_new_audio_seconds': round(sum(c['audio_seconds'] for c in clips_manifest), 2),
        'clips': clips_manifest,
    })

    write_json(kaggle_dir / 'audio_manifest.json', {
        'version': 3,
        'sample_rate': sr,
        'channels': 1,
        'sample_width': 2,
        'reference_included': False,
        'clips': kaggle_clips,
    })
    write_json(kaggle_dir / 'dataset-metadata.json', {
        'title': 'KLTN MultiCourse Benchmark Audio V3',
        'id': 'quyetlengoc/kltn-multicourse-audio-v3',
        'licenses': [{'name': 'other'}],
    })
    print(f"\nPrepared {len(clips_manifest)} pause-aligned clips ({sum(c['audio_seconds'] for c in clips_manifest):.1f}s total).")


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()

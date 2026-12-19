"""
Standalone Local Meeting Audio Studio (http://127.0.0.1:8765) — Zero changes to Next.js frontend.
Features:
  1. Real-time Live Mic Monitoring with Low-Volume / Far-Field warning alerts (250ms packets)
     + Save recording to artifacts/meeting-audio-benchmark/real-recordings/
     + One-click ZipEnhancer + Adaptive AGC + Zipformer Offline/Streaming comparison.
  2. Uploaded Meeting WAV Diagnostics: Timeline warnings, A/B playback, and Zipformer transcription.
"""
import argparse
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sys
import time
import urllib.parse
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

from app.meeting_audio import (
    SAMPLE_RATE,
    MeetingAudioEnhancerPipeline,
    SherpaZipformerOfflineAsr,
    StreamingVolumeMonitor,
    ZipEnhancerOnnxEnhancer,
    analyze_meeting_levels,
)

MODELS_DIR = ROOT / 'artifacts' / 'models'
REAL_REC_DIR = ROOT / 'artifacts' / 'meeting-audio-benchmark' / 'real-recordings'

STUDIO_HTML = """<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Meeting Audio Studio — Cảnh báo Nói bé, ZipEnhancer &amp; Zipformer</title>
<style>
  :root { --bg:#f8fafc; --surface:#fff; --border:#e2e8f0; --text:#0f172a; --muted:#475569; --primary:#1d4ed8; --emerald:#047857; --amber:#b45309; --rose:#be123c; }
  * { box-sizing:border-box; }
  body { margin:0; font:15px/1.6 "Segoe UI", Inter, system-ui, sans-serif; background:var(--bg); color:var(--text); }
  header { background:linear-gradient(135deg,#0f172a,#1e3a8a); color:#fff; padding:20px 24px; }
  .container { max-width:1120px; margin:0 auto; padding:16px 20px 48px; }
  .card { background:var(--surface); border:1px solid var(--border); border-radius:12px; padding:20px 24px; margin-bottom:18px; }
  .btn { border:none; border-radius:8px; padding:10px 16px; font-weight:700; cursor:pointer; font-size:14px; }
  .btn-primary { background:var(--primary); color:#fff; }
  .btn-danger { background:var(--rose); color:#fff; }
  .btn-ok { background:var(--emerald); color:#fff; }
  .btn:disabled { opacity:0.5; cursor:not-allowed; }
  .status-banner { padding:16px 20px; border-radius:10px; font-weight:700; font-size:16px; margin:14px 0; border:2px solid var(--border); }
  .sev-ok { background:#ecfdf5; border-color:#34d399; color:var(--emerald); }
  .sev-warning { background:#fffbeb; border-color:#fbbf24; color:var(--amber); }
  .sev-critical { background:#fff1f2; border-color:#fb7185; color:var(--rose); }
  .meter-track { width:100%; height:18px; background:#e2e8f0; border-radius:999px; overflow:hidden; margin:8px 0; }
  .meter-fill { height:100%; width:0%; background:var(--emerald); transition:width 0.1s linear; }
  .grid-2 { display:grid; grid-template-columns:repeat(auto-fit,minmax(380px,1fr)); gap:16px; }
  audio { width:100%; margin:8px 0; }
  .box { background:#f8fafc; border:1px solid var(--border); border-radius:8px; padding:12px; margin-top:6px; min-height:54px; }
</style>
</head>
<body>
<header>
  <div class="container" style="padding:0 20px">
    <h1 style="margin:0 0 4px;font-size:21px">Meeting Audio Studio (Offline CPU): Cảnh báo Nói bé / Xa Micro + ZipEnhancer + Zipformer</h1>
    <p style="margin:0;color:#cbd5e1;font-size:14px">Thử nghiệm trực tiếp bằng Micro thật ở các khoảng cách 0.5m / 2m / 4m hoặc tải file .wav cuộc họp</p>
  </div>
</header>
<main class="container">
  <div class="card">
    <h2 style="margin-top:0">1. Thu Micro Trực tiếp &amp; Cảnh báo Nói bé Thời gian thực (250ms)</h2>
    <div style="display:flex;gap:10px;flex-wrap:wrap">
      <button id="btn-start" class="btn btn-primary" onclick="startMic()">Bắt đầu Thu &amp; Giám sát Micro</button>
      <button id="btn-stop" class="btn btn-danger" onclick="stopAndProcess()" disabled>Dừng, Lưu &amp; Chạy ZipEnhancer + Zipformer</button>
    </div>
    <div style="margin-top:12px">
      <div>Mức âm lượng: <strong id="live-db">— dBFS</strong> &nbsp;|&nbsp; SNR ước lượng: <strong id="live-snr">— dB</strong> &nbsp;|&nbsp; Tụt so với người gần: <strong id="live-drop">— dB</strong></div>
      <div class="meter-track"><div id="meter-bar" class="meter-fill"></div></div>
    </div>
    <div id="live-banner" class="status-banner sev-ok">Sẵn sàng. Hãy bấm "Bắt đầu Thu" rồi thử nói sát mic (0.5m) và lùi ra xa (2–4m).</div>
  </div>

  <div class="card">
    <h2 style="margin-top:0">2. Hoặc Tải File WAV Cuộc họp Có sẵn để Chẩn đoán &amp; Làm sạch</h2>
    <input type="file" id="wav-file" accept=".wav,audio/wav">
    <button class="btn btn-ok" onclick="uploadWav()">Phân tích &amp; Chạy ZipEnhancer + Zipformer</button>
  </div>

  <div id="result-card" class="card" style="display:none">
    <h2 style="margin-top:0">3. Kết quả Đối chứng Trước – Sau Tăng cường Âm thanh</h2>
    <div id="diag-summary"></div>
    <div class="grid-2" style="margin-top:12px">
      <div>
        <strong>Bản Gốc (Chưa xử lý):</strong>
        <audio id="audio-raw" controls></audio>
        <div class="box" id="text-raw"></div>
      </div>
      <div>
        <strong>Sau ZipEnhancer + Adaptive AGC (Đề xuất):</strong>
        <audio id="audio-enh" controls></audio>
        <div class="box" id="text-enh" style="background:#f0fdf4"></div>
      </div>
    </div>
  </div>
</main>
<script>
let audioCtx, mediaStream, processor, recordedChunks = [], liveTimer, pendingBuf = [];
let sessionId = '';

function downsampleTo16k(float32Arr, inRate) {
  if (inRate === 16000) return float32Arr;
  const ratio = inRate / 16000;
  const outLen = Math.floor(float32Arr.length / ratio);
  const out = new Float32Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const idx = Math.floor(i * ratio);
    out[i] = float32Arr[idx];
  }
  return out;
}

async function startMic() {
  sessionId = 'rec_' + Date.now();
  recordedChunks = [];
  pendingBuf = [];
  await fetch('/api/live/reset?sid=' + sessionId, { method: 'POST' });
  mediaStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
  audioCtx = new AudioContext();
  const src = audioCtx.createMediaStreamSource(mediaStream);
  processor = audioCtx.createScriptProcessor(4096, 1, 1);
  processor.onaudioprocess = (e) => {
    const f16 = downsampleTo16k(e.inputBuffer.getChannelData(0), audioCtx.sampleRate);
    recordedChunks.push(f16);
    for (let i = 0; i < f16.length; i++) pendingBuf.push(f16[i]);
  };
  src.connect(processor);
  processor.connect(audioCtx.destination);
  document.getElementById('btn-start').disabled = true;
  document.getElementById('btn-stop').disabled = false;

  liveTimer = setInterval(async () => {
    if (pendingBuf.length < 3200) return;
    const pkt = new Float32Array(pendingBuf.splice(0, pendingBuf.length));
    const resp = await fetch('/api/live/chunk?sid=' + sessionId, {
      method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: pkt.buffer
    });
    const m = await resp.json();
    document.getElementById('live-db').textContent = m.rms_dbfs + ' dBFS';
    document.getElementById('live-snr').textContent = m.snr_db + ' dB';
    document.getElementById('live-drop').textContent = m.relative_drop_db + ' dB';
    const pct = Math.max(0, Math.min(100, (m.rms_dbfs + 60) * 2.0));
    const bar = document.getElementById('meter-bar');
    bar.style.width = pct + '%';
    bar.style.background = m.severity === 'critical' ? 'var(--rose)' : (m.severity === 'warning' ? 'var(--amber)' : 'var(--emerald)');
    const banner = document.getElementById('live-banner');
    banner.className = 'status-banner sev-' + m.severity;
    banner.textContent = (m.is_speech ? '[ĐANG NÓI] ' : '[YÊN LẶNG] ') + m.reason;
  }, 260);
}

async function stopAndProcess() {
  clearInterval(liveTimer);
  processor.disconnect();
  mediaStream.getTracks().forEach(t => t.stop());
  await audioCtx.close();
  document.getElementById('btn-start').disabled = false;
  document.getElementById('btn-stop').disabled = true;

  let total = recordedChunks.reduce((s, c) => s + c.length, 0);
  const full = new Float32Array(total);
  let off = 0;
  for (const c of recordedChunks) { full.set(c, off); off += c.length; }

  document.getElementById('live-banner').textContent = 'Đang chạy ZipEnhancer + Adaptive AGC + Zipformer trên CPU...';
  const resp = await fetch('/api/process/pcm16k?sid=' + sessionId, {
    method: 'POST',
    headers: { 'Content-Type': 'application/octet-stream' },
    body: full.buffer
  });
  showResult(await resp.json());
}

async function uploadWav() {
  const f = document.getElementById('wav-file').files[0];
  if (!f) return alert('Vui lòng chọn file .wav');
  const buf = await f.arrayBuffer();
  const resp = await fetch('/api/process/wav', { method: 'POST', body: buf });
  showResult(await resp.json());
}

function showResult(res) {
  document.getElementById('result-card').style.display = 'block';
  const warns = (res.diagnostics.warnings || []).map(w => `<li>${w.message}</li>`).join('');
  document.getElementById('diag-summary').innerHTML = `
    <div><strong>Chênh lệch âm lượng Trước &rarr; Sau:</strong> ${res.diagnostics.loudness_disparity_db} dB &rarr; ${res.enhanced_disparity_db} dB |
    <strong>Thời gian xử lý:</strong> ${res.elapsed_s}s</div>
    ${warns ? '<ul>' + warns + '</ul>' : '<div style="color:var(--emerald)">Không phát hiện đoạn nói quá nhỏ.</div>'}
  `;
  document.getElementById('audio-raw').src = 'data:audio/wav;base64,' + res.raw_wav_b64;
  document.getElementById('audio-enh').src = 'data:audio/wav;base64,' + res.enh_wav_b64;
  document.getElementById('text-raw').textContent = 'Zipformer (Gốc): ' + (res.raw_text || '(trống)');
  document.getElementById('text-enh').textContent = 'Zipformer (Sau Enhance): ' + (res.enh_text || '(trống)');
}
</script>
</body>
</html>
"""


class StudioState:
    def __init__(self):
        self.monitors: dict[str, StreamingVolumeMonitor] = {}
        self.zipenhancer = ZipEnhancerOnnxEnhancer(MODELS_DIR / 'zipenhancer-onnx', num_threads=4)
        self.pipeline = MeetingAudioEnhancerPipeline(zipenhancer=self.zipenhancer, target_dbfs=-18.5)
        self.asr = SherpaZipformerOfflineAsr(MODELS_DIR / 'zipformer-vi-30m-int8', num_threads=4)


def _pcm_to_wav_b64(pcm: np.ndarray, sr: int = SAMPLE_RATE) -> str:
    buf = io.BytesIO()
    sf.write(buf, pcm, sr, format='WAV')
    return base64.b64encode(buf.getvalue()).decode('ascii')


def make_handler(state: StudioState):
    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, obj: dict, code: int = 200):
            body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == '/' or self.path.startswith('/?'):
                body = STUDIO_HTML.encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self._send_json({'error': 'Not found'}, 404)

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            sid = qs.get('sid', ['default'])[0]
            length = int(self.headers.get('Content-Length', '0'))
            raw_bytes = self.rfile.read(length) if length > 0 else b''

            if parsed.path == '/api/live/reset':
                state.monitors[sid] = StreamingVolumeMonitor(sample_rate=SAMPLE_RATE, window_ms=250)
                return self._send_json({'ok': True})

            if parsed.path == '/api/live/chunk':
                mon = state.monitors.setdefault(sid, StreamingVolumeMonitor(sample_rate=SAMPLE_RATE, window_ms=250))
                pcm = np.frombuffer(raw_bytes, dtype=np.float32)
                m = mon.process_window(pcm)
                return self._send_json(m.__dict__)

            if parsed.path in ('/api/process/pcm16k', '/api/process/wav'):
                t0 = time.perf_counter()
                if parsed.path == '/api/process/pcm16k':
                    pcm = np.frombuffer(raw_bytes, dtype=np.float32).copy()
                    REAL_REC_DIR.mkdir(parents=True, exist_ok=True)
                    sf.write(str(REAL_REC_DIR / f'{sid}_raw.wav'), pcm, SAMPLE_RATE)
                else:
                    pcm, sr = sf.read(io.BytesIO(raw_bytes), dtype='float32')
                    if pcm.ndim > 1:
                        pcm = np.mean(pcm, axis=1)
                    if sr != SAMPLE_RATE:
                        from scipy import signal
                        pcm = signal.resample_poly(pcm, SAMPLE_RATE, sr).astype(np.float32)

                diag = analyze_meeting_levels(pcm)
                enh = state.pipeline.run(pcm, mode='zipenhancer_plus_agc')
                diag_enh = analyze_meeting_levels(enh)
                raw_txt = state.asr.transcribe_pcm(pcm, SAMPLE_RATE)['text']
                enh_txt = state.asr.transcribe_pcm(enh, SAMPLE_RATE)['text']
                return self._send_json({
                    'elapsed_s': round(time.perf_counter() - t0, 2),
                    'diagnostics': {
                        'loudness_disparity_db': diag.loudness_disparity_db,
                        'overall_severity': diag.overall_severity,
                        'warnings': [w.__dict__ for w in diag.warnings],
                    },
                    'enhanced_disparity_db': diag_enh.loudness_disparity_db,
                    'raw_text': raw_txt,
                    'enh_text': enh_txt,
                    'raw_wav_b64': _pcm_to_wav_b64(pcm),
                    'enh_wav_b64': _pcm_to_wav_b64(enh),
                })

            self._send_json({'error': 'Unknown endpoint'}, 404)

    return Handler


def main():
    parser = argparse.ArgumentParser(description='Run standalone Live Meeting Audio Studio')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    state = StudioState()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), make_handler(state))
    print(f'Meeting Audio Studio running at http://127.0.0.1:{args.port}')
    server.serve_forever()


if __name__ == '__main__':
    main()

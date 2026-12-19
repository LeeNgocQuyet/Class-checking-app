"""Build the unbiased Consensus Annotation Studio HTML for fast human verification of the 30 V3 clips."""
import difflib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def compute_consensus_and_diffs(text_a: str, text_b: str) -> tuple[str, list[dict]]:
    toks_a = text_a.split()
    toks_b = text_b.split()
    low_a = [t.lower().strip('.,?!:;()[]"\'') for t in toks_a]
    low_b = [t.lower().strip('.,?!:;()"\'') for t in toks_b]

    matcher = difflib.SequenceMatcher(None, low_a, low_b, autojunk=False)
    draft_parts = []
    conflicts = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            draft_parts.append(' '.join(toks_a[i1:i2]))
        else:
            span_a = ' '.join(toks_a[i1:i2]).strip()
            span_b = ' '.join(toks_b[j1:j2]).strip()
            # Keep neutral readable draft without punctuation clutter, record conflict explicitly so user reviews it
            chosen = span_a if len(span_a) >= len(span_b) else span_b
            if chosen:
                draft_parts.append(chosen)
            if span_a.lower() != span_b.lower():
                conflicts.append({
                    'option_a': span_a or '(trống)',
                    'option_b': span_b or '(trống)',
                })
    draft = ' '.join(p for p in draft_parts if p).strip()
    return draft, conflicts


def main():
    bench_dir = ROOT / 'artifacts' / 'benchmark-v3'
    manifest = json.loads((bench_dir / 'manifest.json').read_text(encoding='utf-8'))
    kaggle_json = bench_dir / 'kaggle-output' / 'multicourse_stt_v3' / 'multicourse_v3_results.json'

    models_by_key = {}
    if kaggle_json.is_file():
        kdata = json.loads(kaggle_json.read_text(encoding='utf-8'))
        models_by_key = {m['key']: {c['clip_code']: c['transcription'] for c in m.get('clips', [])}
                         for m in kdata.get('models', []) if m.get('status') == 'succeeded'}

    pm_map = models_by_key.get('phowhisper_medium_vad', {})
    tb_map = models_by_key.get('whisper_turbo_vad', {})

    studio_clips = []
    for clip in manifest['clips']:
        code = clip['clip_code']
        existing_ref = (bench_dir / clip['reference_file']).read_text(encoding='utf-8').strip()
        pm_txt = pm_map.get(code, '')
        tb_txt = tb_map.get(code, '')
        if pm_txt and tb_txt:
            draft, conflicts = compute_consensus_and_diffs(pm_txt, tb_txt)
        else:
            draft, conflicts = pm_txt or tb_txt, []

        studio_clips.append({
            'clip_index': clip['clip_index'],
            'clip_code': code,
            'id': clip['id'],
            'course': clip['course'],
            'split': clip['split'],
            'audio_rel': clip['file'],
            'source_file': clip['source_file'],
            'start_seconds': clip['start_seconds'],
            'end_seconds': clip['end_seconds'],
            'audio_seconds': clip['audio_seconds'],
            'existing_ref': existing_ref,
            'draft_consensus': draft,
            'model_a_text': pm_txt,
            'model_b_text': tb_txt,
            'conflicts': conflicts[:14],
        })

    payload_json = json.dumps(studio_clips, ensure_ascii=False)

    html = f"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Annotation Studio V3 — Duyệt Nhãn Nhanh 3 Môn Học (30 Đoạn Ngắn)</title>
<style>
  :root {{
    --bg: #f8fafc; --surface: #ffffff; --border: #e2e8f0;
    --text: #0f172a; --muted: #475569; --primary: #1d4ed8;
    --primary-soft: #dbeafe; --emerald: #047857; --emerald-soft: #d1fae5;
    --amber: #b45309; --amber-soft: #fef3c7;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font: 15px/1.6 "Segoe UI", system-ui, sans-serif; background: var(--bg); color: var(--text); }}
  header {{ background: #0f172a; color: #fff; padding: 18px 24px; position: sticky; top: 0; z-index: 40; box-shadow: 0 2px 8px rgba(0,0,0,0.12); }}
  .header-row {{ max-width: 1180px; margin: 0 auto; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }}
  header h1 {{ margin: 0; font-size: 19px; }}
  .btn {{ border: 1px solid transparent; padding: 8px 14px; border-radius: 8px; font-weight: 600; font-size: 13.5px; cursor: pointer; }}
  .btn-primary {{ background: #2563eb; color: #fff; }}
  .btn-emerald {{ background: #059669; color: #fff; }}
  .btn-outline {{ background: #fff; color: var(--text); border-color: var(--border); }}
  .container {{ max-width: 1180px; margin: 20px auto 60px; padding: 0 20px; }}
  .toolbar {{ display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 16px; align-items: center; }}
  .filter-tab {{ border: 1px solid var(--border); background: #fff; padding: 7px 14px; border-radius: 8px; font-weight: 600; cursor: pointer; }}
  .filter-tab.active {{ background: var(--primary); color: #fff; border-color: var(--primary); }}
  .clip-card {{ background: var(--surface); border: 2px solid var(--border); border-radius: 12px; padding: 18px 20px; margin-bottom: 18px; }}
  .clip-card.confirmed {{ border-color: #10b981; background: #f0fdf4; }}
  .clip-top {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 8px; }}
  .badge {{ display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 12px; font-weight: 700; }}
  .b-calc {{ background: #dbeafe; color: #1d4ed8; }}
  .b-dsa {{ background: #ede9fe; color: #6d28d9; }}
  .b-la {{ background: #fef3c7; color: #b45309; }}
  .b-ok {{ background: var(--emerald-soft); color: var(--emerald); }}
  .b-pend {{ background: #f1f5f9; color: var(--muted); }}
  audio {{ width: 100%; margin: 6px 0; }}
  .speed-bar {{ display: flex; gap: 6px; align-items: center; margin-bottom: 8px; font-size: 12.5px; color: var(--muted); }}
  .speed-btn {{ border: 1px solid var(--border); background: #fff; padding: 2px 8px; border-radius: 5px; cursor: pointer; font-size: 12px; }}
  .conflicts-box {{ background: #fffbeb; border: 1px solid #fde68a; border-radius: 8px; padding: 8px 12px; margin: 8px 0; font-size: 13px; }}
  .conflict-pill {{ display: inline-block; background: #fff; border: 1px solid #fcd34d; border-radius: 6px; padding: 2px 8px; margin: 3px 4px 3px 0; }}
  textarea {{ width: 100%; min-height: 82px; padding: 10px 12px; border: 1px solid #cbd5e1; border-radius: 8px; font: 15px/1.55 "Segoe UI", sans-serif; resize: vertical; }}
  textarea:focus {{ outline: 2px solid var(--primary); border-color: transparent; }}
  details {{ font-size: 13px; color: var(--muted); margin-top: 6px; }}
  .note-input {{ width: 100%; padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; margin-top: 6px; }}
</style>
</head>
<body>
<header>
  <div class="header-row">
    <div>
      <h1>Annotation Studio V3 — Kiểm duyệt Nhanh 30 Đoạn Ngắn (3 Môn học)</h1>
      <div style="font-size:13px;color:#cbd5e1" id="progress-text">Đã xác nhận: 0 / 30 đoạn (Tự động lưu nháp trên trình duyệt)</div>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
      <button class="btn btn-emerald" onclick="exportConfirmedJson()">&#128190; Xuất File Nhãn Chuẩn (multicourse_references_v3.json)</button>
    </div>
  </div>
</header>

<div class="container">
  <div style="background:#eff6ff;border-left:4px solid #2563eb;padding:12px 16px;border-radius:0 8px 8px 0;margin-bottom:16px;font-size:14px">
    <strong>Hướng dẫn duyệt cực nhanh (chỉ ~25–30s mỗi đoạn, cắt sẵn theo nhịp nghỉ không đứt từ):</strong><br>
    1. Bấm phát Audio, nhìn lướt ô văn bản gợi ý (những chỗ 2 mô hình nghe khác nhau đã được <strong>tô vàng ở hộp Chỗ cần nghe kỹ</strong>).<br>
    2. Sửa lại cho đúng nguyên văn lời giảng viên thực tế nói (giữ từ lặp/nói nhầm nếu có), rồi bấm <strong>"&#10003; Xác nhận đoạn này"</strong>.<br>
    3. Khi xong (hoặc muốn lưu từng đợt), bấm nút xanh lá <strong>"Xuất File Nhãn Chuẩn (multicourse_references_v3.json)"</strong> ở góc phải trên cùng!
  </div>

  <div class="toolbar">
    <button class="filter-tab active" onclick="setFilter('all', this)">Tất cả (30)</button>
    <button class="filter-tab" onclick="setFilter('calculus', this)">Môn 1: Giải tích 1 (10)</button>
    <button class="filter-tab" onclick="setFilter('dsa', this)">Môn 2: DSA Test (8)</button>
    <button class="filter-tab" onclick="setFilter('linear_algebra', this)">Môn 3: Đại số tuyến tính (12)</button>
  </div>

  <div id="clips-list"></div>
</div>

<script>
const CLIPS = {payload_json};
const STORAGE_KEY = 'kltn_annotation_studio_v3_state';
let currentFilter = 'all';

function loadState() {{
  try {{
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) return JSON.parse(raw);
  }} catch (e) {{}}
  return {{}};
}}

let state = loadState();
CLIPS.forEach(c => {{
  if (!state[c.clip_code]) {{
    state[c.clip_code] = {{
      text: c.existing_ref || c.draft_consensus || '',
      confirmed: Boolean(c.existing_ref),
      notes: ''
    }};
  }}
}});

function saveState() {{
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  updateProgress();
}}

function updateProgress() {{
  const done = CLIPS.filter(c => state[c.clip_code]?.confirmed && state[c.clip_code]?.text.trim().length > 0).length;
  document.getElementById('progress-text').textContent = `Đã xác nhận: ${{done}} / ${{CLIPS.length}} đoạn (Tự động lưu nháp trên trình duyệt)`;
}}

function courseLabel(course) {{
  if (course === 'calculus') return ['Giải tích 1', 'b-calc'];
  if (course === 'dsa') return ['DSA', 'b-dsa'];
  return ['Đại số tuyến tính', 'b-la'];
}}

function setSpeed(code, rate) {{
  const el = document.getElementById('audio-' + code);
  if (el) {{ el.playbackRate = rate; el.play(); }}
}}

function rewindAudio(code, sec) {{
  const el = document.getElementById('audio-' + code);
  if (el) {{ el.currentTime = Math.max(0, el.currentTime - sec); el.play(); }}
}}

function onTextChange(code, val) {{
  state[code].text = val;
  saveState();
}}

function onNoteChange(code, val) {{
  state[code].notes = val;
  saveState();
}}

function toggleConfirm(code) {{
  if (!state[code].text.trim()) {{
    alert('Vui lòng kiểm tra nội dung văn bản trước khi xác nhận!');
    return;
  }}
  state[code].confirmed = !state[code].confirmed;
  saveState();
  renderList();
}}

function setFilter(f, btn) {{
  currentFilter = f;
  document.querySelectorAll('.filter-tab').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderList();
}}

function renderList() {{
  const list = document.getElementById('clips-list');
  const visible = CLIPS.filter(c => currentFilter === 'all' || c.course === currentFilter);
  list.innerHTML = visible.map(c => {{
    const st = state[c.clip_code];
    const [cName, cClass] = courseLabel(c.course);
    const conflictsHtml = c.conflicts.length > 0
      ? `<div class="conflicts-box"><strong>Chỗ 2 mô hình nghe khác nhau (cần chú ý nghe):</strong><br>` +
        c.conflicts.map(cf => `<span class="conflict-pill">A: <em>${{cf.option_a}}</em> &nbsp;|&nbsp; B: <em>${{cf.option_b}}</em></span>`).join('') +
        `</div>`
      : '';
    return `<div class="clip-card ${{st.confirmed ? 'confirmed' : ''}}" id="card-${{c.clip_code}}">
      <div class="clip-top">
        <div>
          <strong>#${{String(c.clip_index).padStart(2, '0')}} (${{c.clip_code}})</strong>
          <span class="badge ${{cClass}}">${{cName}}</span>
          <span class="badge" style="background:#f1f5f9">${{c.split.toUpperCase()}}</span>
          <span style="font-size:13px;color:var(--muted);margin-left:6px">${{c.source_file}} (${{c.start_seconds}}s – ${{c.end_seconds}}s | ${{c.audio_seconds}}s)</span>
        </div>
        <div>
          <span class="badge ${{st.confirmed ? 'b-ok' : 'b-pend'}}">${{st.confirmed ? 'Đã xác nhận' : 'Chờ duyệt'}}</span>
          <button class="btn ${{st.confirmed ? 'btn-outline' : 'btn-emerald'}}" style="margin-left:6px;padding:5px 12px" onclick="toggleConfirm('${{c.clip_code}}')">
            ${{st.confirmed ? 'Bỏ xác nhận' : '✓ Xác nhận đoạn này'}}
          </button>
        </div>
      </div>
      <audio id="audio-${{c.clip_code}}" controls preload="none" src="${{c.audio_rel}}"></audio>
      <div class="speed-bar">
        <span>Điều khiển nhanh:</span>
        <button class="speed-btn" onclick="rewindAudio('${{c.clip_code}}', 4)">&#8634; Lùi 4s</button>
        <button class="speed-btn" onclick="setSpeed('${{c.clip_code}}', 0.8)">0.8x (Chậm)</button>
        <button class="speed-btn" onclick="setSpeed('${{c.clip_code}}', 1.0)">1.0x</button>
        <button class="speed-btn" onclick="setSpeed('${{c.clip_code}}', 1.25)">1.25x</button>
      </div>
      ${{conflictsHtml}}
      <textarea oninput="onTextChange('${{c.clip_code}}', this.value)" placeholder="Nhập lời giảng thực tế...">${{st.text}}</textarea>
      <input class="note-input" value="${{(st.notes || '').replace(/"/g, '&quot;')}}" oninput="onNoteChange('${{c.clip_code}}', this.value)" placeholder="Ghi chú tùy chọn (nếu giảng viên nói nhầm kiến thức hoặc chỗ khó nghe)...">
      <details>
        <summary>Xem riêng bản thô của PhoWhisper-medium &amp; Whisper-large-v3-turbo</summary>
        <div style="margin-top:4px"><strong>PhoWhisper-medium:</strong> ${{c.model_a_text || '(chưa có)'}}</div>
        <div style="margin-top:2px"><strong>Whisper-turbo:</strong> ${{c.model_b_text || '(chưa có)'}}</div>
      </details>
    </div>`;
  }}).join('');
  updateProgress();
}}

function exportConfirmedJson() {{
  const records = CLIPS.map(c => ({{
    clip_index: c.clip_index,
    clip_code: c.clip_code,
    clip_id: c.id,
    course: c.course,
    split: c.split,
    confirmed: Boolean(state[c.clip_code]?.confirmed),
    reference_text: (state[c.clip_code]?.text || '').trim(),
    notes: (state[c.clip_code]?.notes || '').trim(),
  }}));
  const blob = new Blob([JSON.stringify({{ version: 3, exported_at: new Date().toISOString(), clips: records }}, null, 2)], {{ type: 'application/json;charset=utf-8' }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'multicourse_references_v3.json';
  a.click();
}}

renderList();
</script>
</body>
</html>
"""
    out_file = bench_dir / 'ANNOTATION_STUDIO.html'
    out_file.write_text(html, encoding='utf-8')
    print('Saved Annotation Studio to:', out_file)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()

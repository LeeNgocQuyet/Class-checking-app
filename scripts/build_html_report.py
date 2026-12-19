"""Generate final Multi-Course KLTN HTML presentation report (with confirmed 30-clip V3 benchmark, Literal vs Canonical math normalization, & Offline XLM-RoBERTa MLM)."""
import csv
import json
from pathlib import Path
import sys


def main():
    root = Path(__file__).resolve().parents[1]
    dsa_term_dir = root / 'artifacts' / 'preprocessing' / 'dsa-weighted-terminology'
    calc_term_dir = root / 'artifacts' / 'preprocessing' / 'calculus-weighted-terminology'
    la_term_dir = root / 'artifacts' / 'preprocessing' / 'linear-algebra-weighted-terminology'
    pilot_dir = root / 'artifacts' / 'stt-pilot' / 'dsa-v1'
    scores_v1_dir = root / 'artifacts' / 'stt-pilot' / 'dsa-v1-scores'
    ablation_dir = root / 'artifacts' / 'stt-pilot' / 'dsa-v2-ablation-scores'
    bench_v3_dir = root / 'artifacts' / 'benchmark-v3'

    eval_summary = json.loads((dsa_term_dir / 'evaluation_summary.json').read_text(encoding='utf-8'))
    dsa_rankings = json.loads((dsa_term_dir / 'rankings_by_method.json').read_text(encoding='utf-8'))
    calc_summary = json.loads((calc_term_dir / 'evaluation_summary.json').read_text(encoding='utf-8'))
    calc_rankings = json.loads((calc_term_dir / 'rankings_by_method.json').read_text(encoding='utf-8'))
    la_summary = json.loads((la_term_dir / 'evaluation_summary.json').read_text(encoding='utf-8'))
    la_rankings = json.loads((la_term_dir / 'rankings_by_method.json').read_text(encoding='utf-8'))

    ablation = json.loads((ablation_dir / 'ablation_scores.json').read_text(encoding='utf-8'))
    cross_course = json.loads((bench_v3_dir / 'cross_course_report_data.json').read_text(encoding='utf-8'))
    v3_scores = json.loads((bench_v3_dir / 'scores' / 'multicourse_scores.json').read_text(encoding='utf-8'))

    with (pilot_dir / 'annotations.csv').open(encoding='utf-8-sig', newline='') as f:
        annotations = {row['clip_id']: row for row in csv.DictReader(f)}

    featured_keys = [
        'phowhisper_base',
        'whisper_small',
        'whisper_large_v3_turbo',
        'phowhisper_medium',
        'whisper_turbo_vad_beam5',
        'phowhisper_medium_vad_slide_prompt',
        'whisper_turbo_vad_slide_prompt',
        'phowhisper_medium_slide_phonetic',
        'whisper_turbo_vad_beam5_slide_phonetic',
        'phowhisper_medium_plus_turbo_vad_slide_fusion',
        'phowhisper_medium_plus_turbo_vad_slide_mlm',
    ]
    variants_by_key = {v['key']: v for v in ablation['variants']}
    featured_variants = [variants_by_key[k] for k in featured_keys if k in variants_by_key]

    course_terms = {
        'dsa': {
            'title': 'Cấu trúc Dữ liệu & Giải thuật (DSA — 4 PDF + 2 HTML, 11.852 ứng viên)',
            'summary': eval_summary,
            'top15': {m: dsa_rankings[m][:15] for m in ('keybert', 'weighted_keybert', 'tfidf', 'weighted_tfidf', 'weighted_hybrid')},
        },
        'calculus': {
            'title': 'Giải tích 1 (Calculus — 3 PDF bài giảng, 1.573 ứng viên)',
            'summary': calc_summary,
            'top15': {m: calc_rankings[m][:15] for m in ('keybert', 'weighted_keybert', 'tfidf', 'weighted_tfidf', 'weighted_hybrid')},
        },
        'linear_algebra': {
            'title': 'Đại số Tuyến tính (Linear Algebra — 8 PDF Chương 1–7, 574 trang, 13.120 ứng viên)',
            'summary': la_summary,
            'top15': {m: la_rankings[m][:15] for m in ('keybert', 'weighted_keybert', 'tfidf', 'weighted_tfidf', 'weighted_hybrid')},
        },
    }

    # Build compact V3 models summary + per-clip explorer payload
    v3_order = [
        ('phowhisper_base_vad', 'PhoWhisper-base (Pause-VAD)'),
        ('whisper_small_vad', 'Whisper-small (Pause-VAD)'),
        ('phowhisper_medium_vad', 'PhoWhisper-medium (Pause-VAD)'),
        ('whisper_turbo_vad', 'Whisper-large-v3-turbo (Pause-VAD)'),
        ('slide_weighted_fusion_v3', 'PhoWhisper + Turbo + Slide Fusion'),
        ('slide_weighted_mlm_fusion_v3', 'PhoWhisper + Turbo + Slide + Offline XLM-RoBERTa MLM'),
        ('turbo_slide_mlm_fusion_v3', 'Whisper-turbo + PhoWhisper + Slide + Offline XLM-RoBERTa MLM (Đề xuất V3)'),
    ]
    v3_table_rows = []
    for mkey, label in v3_order:
        if mkey not in v3_scores['models']:
            continue
        md = v3_scores['models'][mkey]
        v3_table_rows.append({
            'key': mkey,
            'label': label,
            'mean_rtf': md.get('mean_rtf'),
            'macro_all': md['macro_average'],
            'macro_test': md['heldout_test_macro_average'],
            'courses': {
                ck: {
                    'all': md['courses'][ck]['all'],
                    'lit_wer': md['courses'][ck]['all_literal']['wer'],
                    'test': md['courses'][ck]['splits'].get('test', {}).get('canonical'),
                    'dev': md['courses'][ck]['splits'].get('dev', {}).get('canonical'),
                }
                for ck in ('calculus', 'dsa', 'linear_algebra') if ck in md['courses']
            },
        })

    pm_v3_clips = {c['clip_code']: c for c in v3_scores['models']['phowhisper_medium_vad']['clips']}
    tb_v3_clips = {c['clip_code']: c for c in v3_scores['models']['whisper_turbo_vad']['clips']}
    pm_mlm_v3_clips = {c['clip_code']: c for c in v3_scores['models']['slide_weighted_mlm_fusion_v3']['clips']}
    tb_mlm_v3_clips = {c['clip_code']: c for c in v3_scores['models']['turbo_slide_mlm_fusion_v3']['clips']}
    v3_clips_explorer = []
    for code in sorted(pm_v3_clips.keys()):
        c0 = pm_v3_clips[code]
        cm_pm = pm_mlm_v3_clips[code]
        cm_tb = tb_mlm_v3_clips[code]
        v3_clips_explorer.append({
            'clip_code': code,
            'course': c0['course'],
            'split': c0['split'],
            'duration_seconds': c0['duration_seconds'],
            'notes': c0['notes'],
            'reference_literal': c0['reference_literal'],
            'reference_canonical': c0['reference_canonical'],
            'pm_text': c0['transcription'],
            'pm_wer': c0['scores_canonical']['wer'],
            'tb_text': tb_v3_clips[code]['transcription'],
            'tb_wer': tb_v3_clips[code]['scores_canonical']['wer'],
            'pm_mlm_text': cm_pm['transcription'],
            'pm_mlm_wer': cm_pm['scores_canonical']['wer'],
            'pm_mlm_edits': cm_pm['correction_edits'],
            'tb_mlm_text': cm_tb['transcription'],
            'tb_mlm_wer': cm_tb['scores_canonical']['wer'],
            'tb_mlm_edits': cm_tb['correction_edits'],
        })

    def build_html(dsa_audio_prefix: str, v3_audio_prefix: str) -> str:
        payload = {
            'eval_summary': eval_summary,
            'course_terms': course_terms,
            'variants': featured_variants,
            'cross_course': cross_course['cross_course_summary'],
            'v3_rows': v3_table_rows,
            'v3_clips': v3_clips_explorer,
            'annotations': annotations,
            'dsa_audio_prefix': dsa_audio_prefix,
            'v3_audio_prefix': v3_audio_prefix,
        }
        data_json = json.dumps(payload, ensure_ascii=False)
        return f"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Báo cáo Tiến độ KLTN (04/12/2026) — Nhận dạng Tiếng nói Bài giảng Đa Môn học với Trọng số Slide &amp; Offline XLM-RoBERTa MLM</title>
<style>
  :root {{
    --bg: #f8fafc;
    --surface: #ffffff;
    --border: #e2e8f0;
    --text: #0f172a;
    --muted: #475569;
    --primary: #1d4ed8;
    --primary-soft: #dbeafe;
    --emerald: #047857;
    --emerald-soft: #d1fae5;
    --amber: #b45309;
    --amber-soft: #fef3c7;
    --rose: #be123c;
    --rose-soft: #ffe4e6;
    --violet: #6d28d9;
    --violet-soft: #ede9fe;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font: 15px/1.62 "Segoe UI", Inter, system-ui, -apple-system, sans-serif;
    background: var(--bg);
    color: var(--text);
  }}
  header {{
    background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
    color: #fff;
    padding: 26px 24px 22px;
  }}
  .container {{ max-width: 1280px; margin: 0 auto; padding: 0 20px; }}
  header h1 {{ margin: 0 0 6px; font-size: 23.5px; font-weight: 700; }}
  header p {{ margin: 0; color: #cbd5e1; font-size: 14.8px; }}
  .nav-bar {{
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    position: sticky;
    top: 0;
    z-index: 30;
    box-shadow: 0 2px 4px rgba(15,23,42,0.04);
  }}
  .nav-inner {{ display: flex; gap: 8px; padding: 10px 0; overflow-x: auto; }}
  .step-btn {{
    border: 1px solid var(--border);
    background: #f8fafc;
    color: var(--muted);
    padding: 8px 14px;
    border-radius: 8px;
    font-size: 13.8px;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }}
  .step-btn.active {{ background: var(--primary); color: #fff; border-color: var(--primary); }}
  main {{ padding: 24px 0 64px; }}
  .section-block {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 24px 28px;
    margin-bottom: 24px;
    box-shadow: 0 1px 3px rgba(15,23,42,0.03);
  }}
  .section-tag {{
    display: inline-block;
    background: var(--primary-soft);
    color: var(--primary);
    font-size: 12px;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 999px;
    margin-bottom: 8px;
  }}
  h2 {{ margin: 0 0 12px; font-size: 20px; color: var(--text); }}
  h3 {{ margin: 18px 0 10px; font-size: 16.5px; }}
  .kpi-row {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
    gap: 14px;
    margin: 16px 0;
  }}
  .kpi-box {{
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 16px;
    background: #f8fafc;
  }}
  .kpi-box .num-big {{ font-size: 23px; font-weight: 800; line-height: 1.25; margin: 4px 0; }}
  .kpi-box .label {{ font-size: 12px; font-weight: 700; color: var(--muted); text-transform: uppercase; }}
  .kpi-box .sub {{ font-size: 13px; color: var(--muted); }}
  .grid-2 {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(440px, 1fr));
    gap: 18px;
  }}
  .callout {{
    border-left: 4px solid var(--primary);
    background: #f8fafc;
    padding: 14px 18px;
    border-radius: 0 8px 8px 0;
    margin: 12px 0;
    font-size: 14.8px;
  }}
  .callout.emerald {{ border-left-color: var(--emerald); background: #f0fdf4; }}
  .callout.amber {{ border-left-color: var(--amber); background: #fffbeb; }}
  .callout.rose {{ border-left-color: var(--rose); background: #fff1f2; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13.8px; margin-top: 8px; }}
  th, td {{ border: 1px solid var(--border); padding: 8px 10px; text-align: left; vertical-align: middle; }}
  th {{ background: #f1f5f9; font-weight: 700; }}
  td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  tr.best-row {{ background: #ecfdf5; }}
  tr.stage5-row {{ background: #dcfce7; font-weight: 600; }}
  tr.neg-row {{ background: #fff1f2; }}
  .pill {{
    display: inline-block;
    padding: 2px 9px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
  }}
  .pill-ok {{ background: var(--emerald-soft); color: var(--emerald); }}
  .pill-err {{ background: var(--rose-soft); color: var(--rose); }}
  .pill-info {{ background: var(--primary-soft); color: var(--primary); }}
  .pill-violet {{ background: var(--violet-soft); color: var(--violet); }}
  .pill-warn {{ background: var(--amber-soft); color: var(--amber); }}
  .filter-bar {{ display: flex; flex-wrap: wrap; gap: 7px; align-items: center; margin: 12px 0; }}
  .btn-chip {{
    border: 1px solid var(--border);
    background: #fff;
    padding: 5px 11px;
    border-radius: 6px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
  }}
  .btn-chip.active {{ background: var(--primary); color: #fff; border-color: var(--primary); }}
  .transcript-box {{
    background: #f8fafc;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 11px 13px;
    font-size: 14.3px;
    margin-top: 6px;
  }}
  audio {{ width: 100%; margin: 8px 0; }}
</style>
</head>
<body>
<header>
  <div class="container">
    <h1>Báo cáo Tiến độ KLTN (04/12/2026): Nhận dạng Tiếng nói Bài giảng Đa Môn học với Trọng số Slide &amp; Mô hình Ngôn ngữ Offline</h1>
    <p>37 Đoạn Audio Chuẩn Đã Xác nhận (1.209,8 giây &gt; 20 phút) trên 3 Môn học (Giải tích 1, DSA, Đại số Tuyến tính) — 100% Tự chủ Offline (Zero External API)</p>
  </div>
</header>

<div class="nav-bar">
  <div class="container nav-inner">
    <button class="step-btn active" onclick="scrollToSection('sec-1', this)">1. Tổng quan Đột phá</button>
    <button class="step-btn" onclick="scrollToSection('sec-2', this)">2. Benchmark Đa Môn V3 (30 clip — Dev &amp; Test)</button>
    <button class="step-btn" onclick="scrollToSection('sec-3', this)">3. Trọng số Slide trên 3 Môn</button>
    <button class="step-btn" onclick="scrollToSection('sec-4', this)">4. Ablation 5 Giai đoạn (Pilot 60s)</button>
    <button class="step-btn" onclick="scrollToSection('sec-5', this)">5. Nghe &amp; Soi Từng Phép Sửa (30 clip V3 &amp; 6 clip DSA)</button>
  </div>
</div>

<main class="container">

  <!-- PHẦN 1 -->
  <section id="sec-1" class="section-block">
    <span class="section-tag">TỔNG HỢP KẾT QUẢ THỰC NGHIỆM (04/12/2026)</span>
    <h2>1. Kết quả toàn diện trên 3 môn học độc lập (Không phụ thuộc API bên ngoài)</h2>

    <div class="kpi-row">
      <div class="kpi-box">
        <div class="label">Tổng Dữ liệu Đã Xác nhận &uarr;</div>
        <div class="num-big" style="color:var(--primary)">1.209,8 giây</div>
        <div class="sub"><strong>37 đoạn</strong> qua 3 môn (Giải tích 1, DSA, Đại số tuyến tính) + <strong>26.545</strong> ứng viên PDF</div>
      </div>
      <div class="kpi-box">
        <div class="label">Macro WER trên 3 Môn V3 &darr;</div>
        <div class="num-big" style="color:var(--emerald)">19,30%</div>
        <div class="sub">Tập <strong>Held-out Test (22 clip khóa cứng): 20,31%</strong> (vượt mọi mô hình đơn)</div>
      </div>
      <div class="kpi-box">
        <div class="label">WER trên Đoạn Dài 60s (DSA) &darr;</div>
        <div class="num-big" style="color:var(--emerald)">36,57% &rarr; 32,75%</div>
        <div class="sub">WWER giảm mạnh <strong>38,13% &rarr; 31,60%</strong>; Giải tích 31s: <strong>33,08%</strong></div>
      </div>
      <div class="kpi-box">
        <div class="label">TER (Lỗi Thuật ngữ) &darr;</div>
        <div class="num-big" style="color:var(--violet)">-50,7% tương đối</div>
        <div class="sub">DSA 60s: <strong>57,98% &rarr; 28,57%</strong>; ĐSTT Test V3: <strong>45,10% &rarr; 37,25%</strong></div>
      </div>
      <div class="kpi-box">
        <div class="label">Nhiễu Slide @Top 30 (Cả 3 môn) &darr;</div>
        <div class="num-big" style="color:var(--emerald)">0,0% Nhiễu</div>
        <div class="sub">NDCG@30 tăng <strong>+178%</strong>; vận hành 100% offline trên CPU/GPU nội bộ</div>
      </div>
    </div>

    <div class="callout emerald">
      <strong>Kiến trúc Tự chủ Hoàn toàn (Self-Hosted) &amp; Đóng góp Phương pháp luận:</strong>
      <ol style="margin:6px 0 0;padding-left:20px">
        <li><strong>Trọng số Văn bản Slide Đa tầng + Lọc Watermark Xuyên Tài liệu (<code>weighting.py</code>):</strong> Xử lý 15 PDF + 2 HTML trên cả 3 môn (kể cả 158 trang công thức Đại số tuyến tính quét OCR Tesseract), triệt tiêu 100% header/footer/slogan lặp xuyên file.</li>
        <li><strong>Hợp nhất Âm vị Liên ngôn ngữ + Hậu kiểm Ngôn ngữ Offline <code>XLM-RoBERTa Masked LM</code> (<code>correction.py</code> + <code>mlm_reranker.py</code>):</strong> Dùng <code>FacebookAI/xlm-roberta-base</code> lưu cục bộ trên máy/VM để chấm điểm <code>Pseudo-Log-Likelihood (PLL)</code> trên CPU mà không tốn phí hay phụ thuộc API LLM bên ngoài.</li>
        <li><strong>Chuẩn hóa Đối xứng Ký hiệu Toán &amp; Lời đọc (<code>canonicalize_spoken_math</code>):</strong> Giữ nguyên 100% tệp chép lời nguyên bản trên đĩa, đồng thời ánh xạ đối xứng hai chiều giữa ký hiệu toán học viết tắt của người chép (<code>2y, 3z, fx0, dn, &lambda;, cos, cotan, arcsin, 18</code>) với lời đọc tiếng Việt của mô hình ASR (<code>hai y, ba z, f x không, d n, lambda, cốt, cô tan, ác sin, mười tám</code>), báo cáo minh bạch song song cả <code>Literal WER</code> và <code>Canonical WER</code>.</li>
      </ol>
    </div>
  </section>

  <!-- PHẦN 2 -->
  <section id="sec-2" class="section-block">
    <span class="section-tag">BENCHMARK ĐA MÔN V3 ĐÃ XÁC NHẬN (30 CLIP = 818,8 GIÂY, CHIA DEV &amp; HELD-OUT TEST)</span>
    <h2>2. Bảng Kết quả Độc lập Từng Môn học + Trung bình Đều (Macro-Average) trên Tập V3</h2>
    <p style="margin:0 0 10px;color:var(--muted)">
      Đánh giá trên <strong>30 clip cắt theo khoảng lặng tự nhiên (~27s/clip)</strong> gồm: <strong>Giải tích 1</strong> (10 clip: 4 Dev + 6 Test), <strong>DSA</strong> (8 clip Test mới), <strong>Đại số Tuyến tính</strong> (12 clip từ 6 bài giảng: 4 Dev + 8 Test). Toàn bộ tham số mô hình được đóng băng trước khi chấm 22 clip <code>Held-out Test</code>.
    </p>
    <table>
      <thead>
        <tr>
          <th rowspan="2">Cấu hình Mô hình (Pause-VAD + Beam=5)</th>
          <th colspan="2" class="num" style="text-align:center;background:#eff6ff">Giải tích 1 (10 clip)</th>
          <th colspan="2" class="num" style="text-align:center;background:#ecfdf5">CTDL &amp; GT — DSA (8 clip)</th>
          <th colspan="2" class="num" style="text-align:center;background:#fefce8">Đại số Tuyến tính (12 clip)</th>
          <th colspan="3" class="num" style="text-align:center;background:#f5f3ff">Trung bình Đều 3 Môn (Macro)</th>
          <th class="num" rowspan="2">Held-out Test<br>Macro WER &darr;</th>
        </tr>
        <tr>
          <th class="num">WER &darr;</th>
          <th class="num">TER &darr;</th>
          <th class="num">WER &darr;</th>
          <th class="num">TER &darr;</th>
          <th class="num">WER &darr;</th>
          <th class="num">TER &darr;</th>
          <th class="num">Canonical WER &darr;</th>
          <th class="num">Literal WER</th>
          <th class="num">Macro TER &darr;</th>
        </tr>
      </thead>
      <tbody id="v3-main-tbody"></tbody>
    </table>

    <div class="callout amber" style="margin-top:14px">
      <strong>Phân tích hai phát hiện quan trọng từ Benchmark Đa Môn V3:</strong>
      <ul style="margin:6px 0 0;padding-left:18px">
        <li><strong>Tác động của ký hiệu toán học viết tắt (<code>Literal WER</code> vs. <code>Canonical WER</code>):</strong> Trên <code>Whisper-large-v3-turbo</code>, <code>Literal WER</code> là <code>24,28%</code> nhưng <code>Canonical WER</code> giảm xuống <strong>19,37% (-4,91 điểm %)</strong> hoàn toàn nhờ đối xứng hóa chữ số (<code>1, 2, 18 &harr; một, hai, mười tám</code>), đại số (<code>2y, 3z, fx0, &lambda;</code>) và hàm lượng giác đọc theo âm Việt (<code>cốt &harr; cos</code>).</li>
        <li><strong>Sức mạnh bổ trợ giữa hai họ mô hình + Offline MLM:</strong> Khi lấy <code>PhoWhisper-medium</code> làm khung cho môn DSA nhiều thuật ngữ Anh chêm xen, <code>Slide Fusion</code> kéo <code>WER</code> trên tập Test từ <code>19,03%</code> xuống <strong>16,76%</strong> (<code>TER</code> giảm <code>57,97% &rarr; 43,48%</code>). Khi lấy <code>Whisper-turbo (VAD)</code> làm khung đa môn kết hợp <code>PhoWhisper + Slide + Offline XLM-RoBERTa MLM</code>, hệ thống đạt kỷ lục tốt nhất toàn cục: <strong>Macro WER = 19,30%</strong>, <strong>Held-out Test Macro WER = 20,31%</strong>, hạ <code>TER</code> tập Test môn Đại số tuyến tính xuống <strong>37,25%</strong> (và <strong>34,29%</strong> toàn môn).</li>
      </ul>
    </div>
  </section>

  <!-- PHẦN 3 -->
  <section id="sec-3" class="section-block">
    <span class="section-tag">NHÁNH 1 — TRÍCH XUẤT &amp; GÁN TRỌNG SỐ TEXT TRÊN SLIDE CHO CẢ 3 MÔN</span>
    <h2>3. Đánh giá Chất lượng Thuật ngữ Slide Đa Môn học (Top 30 &amp; Đối chiếu Top 15)</h2>

    <div class="filter-bar">
      <span><strong>Chọn môn học kiểm tra Top 15 thuật ngữ Slide:</strong></span>
      <button class="btn-chip active" onclick="selectCourseTerms('dsa', this)">1. CTDL &amp; Giải thuật (DSA)</button>
      <button class="btn-chip" onclick="selectCourseTerms('calculus', this)">2. Giải tích 1 (Calculus)</button>
      <button class="btn-chip" onclick="selectCourseTerms('linear_algebra', this)">3. Đại số Tuyến tính (Linear Algebra)</button>
    </div>
    <div id="course-term-subtitle" style="font-weight:700;color:var(--primary);margin-bottom:8px"></div>

    <div class="filter-bar">
      <span><strong>So sánh phương pháp:</strong></span>
      <button class="btn-chip active" onclick="renderTop15('keybert', 'weighted_keybert', this)">KeyBERT Gốc vs. Weighted KeyBERT</button>
      <button class="btn-chip" onclick="renderTop15('tfidf', 'weighted_tfidf', this)">TF-IDF Gốc vs. Weighted TF-IDF</button>
      <button class="btn-chip" onclick="renderTop15('keybert', 'weighted_hybrid', this)">KeyBERT Gốc vs. Weighted Hybrid (RRF)</button>
    </div>
    <div class="grid-2">
      <div>
        <h4 id="top15-left-title" style="margin:6px 0">Bản gốc</h4>
        <table>
          <thead><tr><th class="num">#</th><th>Thuật ngữ</th><th>Trạng thái</th></tr></thead>
          <tbody id="top15-left-tbody"></tbody>
        </table>
      </div>
      <div>
        <h4 id="top15-right-title" style="margin:6px 0">Bản có Trọng số Slide V2</h4>
        <table>
          <thead><tr><th class="num">#</th><th>Thuật ngữ</th><th class="num">Trọng số</th><th>Trạng thái</th></tr></thead>
          <tbody id="top15-right-tbody"></tbody>
        </table>
      </div>
    </div>

    <h3 style="margin-top:22px">Bảng Đo Lường Định Lượng 7 Phương Pháp tại Top 30 (Môn DSA)</h3>
    <table>
      <thead>
        <tr>
          <th>Phương pháp</th>
          <th class="num">Nhiễu Slide &darr;</th>
          <th class="num">Cụm liền dòng &uarr;</th>
          <th class="num">Neo Tiêu đề/Định nghĩa &uarr;</th>
          <th class="num">Số từ khớp Audio &uarr;</th>
          <th class="num">Precision@30 &uarr;</th>
          <th class="num">AP@30 &uarr;</th>
          <th class="num">NDCG@30 &uarr;</th>
        </tr>
      </thead>
      <tbody id="v2-term-tbody"></tbody>
    </table>
  </section>

  <!-- PHẦN 4 -->
  <section id="sec-4" class="section-block">
    <span class="section-tag">NHÁNH 2 — ĐỐI CHỨNG ABLATION 5 GIAI ĐOẠN TRÊN ĐOẠN DÀI 60 GIÂY (PILOT V1/V2)</span>
    <h2>4. Bảng Đối chứng Ablation 5 Giai đoạn trên Audio Dài 60s (360s DSA + 31s Giải tích)</h2>
    <table>
      <thead>
        <tr>
          <th>Cấu hình / Giai đoạn Thực nghiệm (Môn DSA — 6 đoạn &times; 60s)</th>
          <th class="num">WER &darr;</th>
          <th class="num">CER &darr;</th>
          <th class="num">WWER &darr;</th>
          <th class="num">TER (Lỗi thuật ngữ) &darr;</th>
          <th class="num">Bắt đúng thuật ngữ &uarr;</th>
          <th class="num">Số cụm sửa</th>
          <th class="num">Sửa nhầm &darr;</th>
          <th class="num">RTF &darr;</th>
        </tr>
      </thead>
      <tbody id="ablation-tbody"></tbody>
    </table>
  </section>

  <!-- PHẦN 5 -->
  <section id="sec-5" class="section-block">
    <span class="section-tag">TRÌNH NGHE AUDIO &amp; KIỂM TRA TỪNG PHÉP SỬA TRÊN CẢ 3 MÔN</span>
    <h2>5. Nghe Audio &amp; Kiểm tra Bản Chép Lời (Literal vs. Canonical) + Phép Sửa XLM-RoBERTa MLM</h2>

    <h3>A. Khám phá 30 Đoạn Đa Môn V3 (Giải tích 1, DSA, Đại số Tuyến tính)</h3>
    <div class="filter-bar">
      <span><strong>Lọc theo môn:</strong></span>
      <button class="btn-chip active" onclick="filterV3Course('all', this)">Tất cả (30)</button>
      <button class="btn-chip" onclick="filterV3Course('calculus', this)">Giải tích 1 (10)</button>
      <button class="btn-chip" onclick="filterV3Course('dsa', this)">DSA (8)</button>
      <button class="btn-chip" onclick="filterV3Course('linear_algebra', this)">Đại số Tuyến tính (12)</button>
    </div>
    <div class="filter-bar" id="v3-clip-bar"></div>
    <div id="v3-clip-inspector"></div>

    <h3 style="margin-top:26px">B. Khám phá 6 Đoạn Dài 60 giây (DSA Pilot V1/V2)</h3>
    <div class="filter-bar" id="clip-bar"></div>
    <div id="clip-inspector"></div>
  </section>

</main>

<script>
const DATA = {data_json};
let currentCourse = 'dsa';
let currentLeftMethod = 'keybert';
let currentRightMethod = 'weighted_keybert';
let currentV3CourseFilter = 'all';

function scrollToSection(id, btn) {{
  document.querySelectorAll('.step-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.getElementById(id).scrollIntoView({{ behavior: 'smooth', block: 'start' }});
}}

function pct(v) {{
  return (v * 100).toFixed(2).replace('.', ',') + '%';
}}

function num(v, d=4) {{
  return Number(v).toFixed(d).replace('.', ',');
}}

function renderV3MainTable() {{
  const tbody = document.getElementById('v3-main-tbody');
  tbody.innerHTML = DATA.v3_rows.map(r => {{
    const isBest = r.key === 'turbo_slide_mlm_fusion_v3';
    const isSubBest = r.key === 'slide_weighted_mlm_fusion_v3' || r.key === 'slide_weighted_fusion_v3';
    const ca = r.courses.calculus.all;
    const ds = r.courses.dsa.all;
    const la = r.courses.linear_algebra.all;
    return `<tr class="${{isBest ? 'stage5-row' : (isSubBest ? 'best-row' : '')}}">
      <td><strong>${{r.label}}</strong></td>
      <td class="num">${{pct(ca.wer)}}</td>
      <td class="num">${{pct(ca.ter)}}</td>
      <td class="num">${{pct(ds.wer)}}</td>
      <td class="num">${{pct(ds.ter)}}</td>
      <td class="num">${{pct(la.wer)}}</td>
      <td class="num"><span class="pill ${{la.ter <= 0.42 ? 'pill-ok' : 'pill-info'}}">${{pct(la.ter)}}</span></td>
      <td class="num"><strong>${{pct(r.macro_all.wer)}}</strong></td>
      <td class="num" style="color:var(--muted)">${{pct(r.macro_all.wer_literal)}}</td>
      <td class="num"><span class="pill ${{r.macro_all.ter <= 0.51 ? 'pill-ok' : 'pill-warn'}}">${{pct(r.macro_all.ter)}}</span></td>
      <td class="num"><strong>${{pct(r.macro_test.wer)}}</strong></td>
    </tr>`;
  }}).join('');
}}

function renderTermTable() {{
  const rows = [
    ['tfidf', 'TF-IDF (Gốc)', false],
    ['bm25', 'Okapi BM25 (Gốc)', false],
    ['keybert', 'KeyBERT MiniLM (Gốc)', false],
    ['weighted_tfidf', 'Weighted TF-IDF (V2)', true],
    ['weighted_bm25', 'Weighted BM25 (V2)', true],
    ['weighted_keybert', 'Weighted KeyBERT (V2)', true],
    ['weighted_hybrid', 'Weighted Hybrid RRF (V2)', true],
  ];
  document.getElementById('v2-term-tbody').innerHTML = rows.map(([k, label, good]) => {{
    const r = DATA.eval_summary.metrics[k]['k=30'];
    return `<tr class="${{good ? 'best-row' : ''}}">
      <td><strong>${{label}}</strong></td>
      <td class="num"><span class="pill ${{r.noise_rate === 0 ? 'pill-ok' : 'pill-err'}}">${{pct(r.noise_rate)}}</span></td>
      <td class="num">${{pct(r.valid_intraline_rate)}}</td>
      <td class="num">${{pct(r.title_or_def_anchor_rate)}}</td>
      <td class="num"><strong>${{r.spoken_term_hits}}</strong> / 68</td>
      <td class="num"><strong>${{pct(r.precision_at_k)}}</strong></td>
      <td class="num">${{num(r.ap_at_k, 4)}}</td>
      <td class="num"><strong>${{num(r.ndcg_at_k, 4)}}</strong></td>
    </tr>`;
  }}).join('');
}}

function badgeForTerm(r) {{
  if (r.noise_category) return `<span class="pill pill-err">&#10007; Nhiễu: ${{r.noise_category}}</span>`;
  if (r.spoken_relevance > 0) return `<span class="pill pill-ok">&#10003; Khớp Audio bài giảng</span>`;
  if (r.in_title_or_heading || r.in_bilingual_def) return `<span class="pill pill-info">Tiêu đề / Định nghĩa Slide</span>`;
  return `<span class="pill" style="background:#f1f5f9">Nội dung thân slide</span>`;
}}

function selectCourseTerms(courseKey, btn) {{
  currentCourse = courseKey;
  if (btn) {{
    btn.parentElement.querySelectorAll('.btn-chip').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
  }}
  renderTop15(currentLeftMethod, currentRightMethod, null);
}}

function renderTop15(leftKey, rightKey, btn) {{
  currentLeftMethod = leftKey;
  currentRightMethod = rightKey;
  if (btn) {{
    btn.parentElement.querySelectorAll('.btn-chip').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
  }}
  const cdata = DATA.course_terms[currentCourse];
  document.getElementById('course-term-subtitle').textContent = 'Đang xem: ' + cdata.title;
  const titles = {{
    'keybert': 'KeyBERT Gốc (Top 15)',
    'tfidf': 'TF-IDF Gốc (Top 15)',
    'weighted_keybert': 'Weighted KeyBERT V2 (Top 15)',
    'weighted_tfidf': 'Weighted TF-IDF V2 (Top 15)',
    'weighted_hybrid': 'Weighted Hybrid RRF V2 (Top 15)',
  }};
  document.getElementById('top15-left-title').textContent = titles[leftKey] || leftKey;
  document.getElementById('top15-right-title').textContent = titles[rightKey] || rightKey;

  document.getElementById('top15-left-tbody').innerHTML = (cdata.top15[leftKey] || []).map(r => `
    <tr style="${{r.noise_category ? 'background:#fff1f2' : (r.spoken_relevance > 0 ? 'background:#ecfdf5' : '')}}">
      <td class="num">${{r.rank}}</td>
      <td><strong>${{r.term}}</strong></td>
      <td>${{badgeForTerm(r)}}</td>
    </tr>
  `).join('');

  document.getElementById('top15-right-tbody').innerHTML = (cdata.top15[rightKey] || []).map(r => `
    <tr style="${{r.spoken_relevance > 0 ? 'background:#ecfdf5' : ''}}">
      <td class="num">${{r.rank}}</td>
      <td><strong>${{r.term}}</strong></td>
      <td class="num">${{num(r.total_weight, 2)}}x</td>
      <td>${{badgeForTerm(r)}}</td>
    </tr>
  `).join('');
}}

function renderAblationTable() {{
  const tbody = document.getElementById('ablation-tbody');
  tbody.innerHTML = DATA.variants.map(v => {{
    const c = v.overall_canonical;
    const imp = v.overall_correction_impact;
    const isStage5 = v.key === 'phowhisper_medium_plus_turbo_vad_slide_mlm';
    const isBest = v.key === 'phowhisper_medium_plus_turbo_vad_slide_fusion' || v.key === 'whisper_turbo_vad_beam5_slide_phonetic';
    const isNeg = v.stage === '3_slide_prompt';
    const overStr = imp ? (imp.over_corrected_spans === 0 ? `<span class="pill pill-ok">0 (0,0%)</span>` : `<span class="pill pill-warn">${{imp.over_corrected_spans}}</span>`) : '—';
    return `<tr class="${{isStage5 ? 'stage5-row' : (isBest ? 'best-row' : (isNeg ? 'neg-row' : ''))}}">
      <td><strong>${{v.label}}</strong></td>
      <td class="num"><strong>${{pct(c.wer)}}</strong></td>
      <td class="num">${{pct(c.cer)}}</td>
      <td class="num"><strong>${{pct(c.wwer)}}</strong></td>
      <td class="num"><span class="pill ${{c.ter <= 0.30 ? 'pill-ok' : (c.ter <= 0.42 ? 'pill-info' : 'pill-err')}}">${{pct(c.ter)}}</span></td>
      <td class="num"><strong>${{pct(c.term_recall)}}</strong> (${{c.matched_term_occurrences}}/${{c.reference_term_occurrences}})</td>
      <td class="num">${{v.total_correction_edits || 0}}</td>
      <td class="num">${{overStr}}</td>
      <td class="num">${{num(v.mean_rtf || 0, 4)}}</td>
    </tr>`;
  }}).join('');
}}

function filterV3Course(ck, btn) {{
  currentV3CourseFilter = ck;
  if (btn) {{
    btn.parentElement.querySelectorAll('.btn-chip').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
  }}
  renderV3ClipBar();
}}

function renderV3ClipBar() {{
  const filtered = DATA.v3_clips.filter(c => currentV3CourseFilter === 'all' || c.course === currentV3CourseFilter);
  const defIdx = filtered.findIndex(c => c.clip_code === 'mc-21');
  const pickIdx = defIdx >= 0 ? defIdx : 0;
  document.getElementById('v3-clip-bar').innerHTML = filtered.map((c, i) => `
    <button class="btn-chip ${{i === pickIdx ? 'active' : ''}}" onclick="showV3Clip('${{c.clip_code}}', this)">
      ${{c.clip_code}} (${{c.course === 'calculus' ? 'GT1' : (c.course === 'dsa' ? 'DSA' : 'ĐSTT')}}/${{c.split}})
    </button>
  `).join('');
  if (filtered.length > 0) showV3Clip(filtered[pickIdx].clip_code, null);
}}

function showV3Clip(code, btn) {{
  if (btn) {{
    btn.parentElement.querySelectorAll('.btn-chip').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
  }}
  const c = DATA.v3_clips.find(x => x.clip_code === code);
  const allEdits = [...(c.pm_mlm_edits || []), ...(c.tb_mlm_edits || [])];
  const editHtml = allEdits.map(e => {{
    const isMlm = (e.source || '').startsWith('mlm_');
    const extra = e.delta_pll !== undefined ? `, &Delta;PLL=+${{num(e.delta_pll, 2)}}` : '';
    return `<span class="pill ${{isMlm ? 'pill-violet' : 'pill-ok'}}" style="font-size:12.5px;margin:2px">
      "${{e.original}}" &rarr; <strong>"${{e.replacement}}"</strong> (${{isMlm ? 'XLM-RoBERTa MLM' : 'Slide/Dual-ASR'}}${{extra}})
    </span>`;
  }}).join(' ');

  document.getElementById('v3-clip-inspector').innerHTML = `
    <div style="border:1px solid var(--border);border-radius:10px;padding:16px;background:#fff">
      <div>
        <strong>Mã đoạn:</strong> <code>${{c.clip_code}}</code> &nbsp;|&nbsp;
        <strong>Môn:</strong> <code>${{c.course}}</code> &nbsp;|&nbsp;
        <strong>Tập:</strong> <span class="pill ${{c.split === 'test' ? 'pill-violet' : 'pill-info'}}">${{c.split.toUpperCase()}}</span> &nbsp;|&nbsp;
        <strong>Thời lượng:</strong> ${{c.duration_seconds}}s
      </div>
      ${{c.notes ? `<div style="color:var(--amber);font-size:13.8px;margin-top:4px"><strong>Ghi chú người gán nhãn:</strong> ${{c.notes}}</div>` : ''}}
      <audio controls preload="metadata" src="${{DATA.v3_audio_prefix}}${{c.clip_code}}.wav"></audio>

      <div class="grid-2" style="margin-top:8px">
        <div>
          <strong>Reference Gốc (Literal — Nguyên văn người gán nhãn):</strong>
          <div class="transcript-box">${{c.reference_literal}}</div>
        </div>
        <div>
          <strong>Reference Chuẩn hóa Ký hiệu &amp; Lời đọc (Symmetric Canonical):</strong>
          <div class="transcript-box" style="background:#eff6ff;border-color:#bfdbfe">${{c.reference_canonical}}</div>
        </div>
      </div>

      <div style="margin-top:12px;padding:10px 14px;background:#ecfdf5;border:1px solid #a7f3d0;border-radius:8px">
        <strong>Các phép sửa tự động từ Slide + Offline XLM-RoBERTa MLM trên đoạn này:</strong>
        <div style="margin-top:4px">${{editHtml || '<em style="color:var(--muted)">Giữ nguyên (Không cần sửa)</em>'}}</div>
      </div>

      <div class="grid-2" style="margin-top:12px">
        <div>
          <strong>PhoWhisper-medium + Slide + Offline MLM</strong>
          <span class="pill pill-info">Canonical WER: ${{pct(c.pm_mlm_wer)}}</span>
          <span style="font-size:12.5px;color:var(--muted)">(Gốc: ${{pct(c.pm_wer)}})</span>
          <div class="transcript-box">${{c.pm_mlm_text}}</div>
        </div>
        <div>
          <strong>Whisper-turbo + PhoWhisper + Slide + Offline MLM</strong>
          <span class="pill pill-ok">Canonical WER: ${{pct(c.tb_mlm_wer)}}</span>
          <span style="font-size:12.5px;color:var(--muted)">(Gốc: ${{pct(c.tb_wer)}})</span>
          <div class="transcript-box" style="background:#f0fdf4;border-color:#bbf7d0">${{c.tb_mlm_text}}</div>
        </div>
      </div>
    </div>
  `;
}}

function renderClipBar() {{
  const clips = DATA.variants[0].clips;
  document.getElementById('clip-bar').innerHTML = `<span><strong>Chọn đoạn 60s DSA:</strong></span>` + clips.map((c, i) => `
    <button class="btn-chip ${{i === 4 ? 'active' : ''}}" onclick="showClip(${{i}}, this)">
      Clip 0${{c.clip_index}} (${{c.source_file.includes('buổi-7') ? 'Buổi 7' : 'Tuần 10'}}: ${{c.start_seconds}}–${{c.end_seconds}}s)
    </button>
  `).join('');
  showClip(4);
}}

function showClip(idx, btn) {{
  if (btn) {{
    btn.parentElement.querySelectorAll('.btn-chip').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
  }}
  const baseMed = DATA.variants.find(v => v.key === 'phowhisper_medium').clips[idx];
  const fused = DATA.variants.find(v => v.key === 'phowhisper_medium_plus_turbo_vad_slide_mlm').clips[idx];
  const ann = DATA.annotations[baseMed.clip_id] || {{}};

  const editPills = (fused.correction_edits || []).map(e => {{
    const isMlm = (e.source || '').startsWith('mlm_');
    const extra = e.delta_pll !== undefined ? `, &Delta;PLL=+${{num(e.delta_pll, 2)}}` : '';
    return `<span class="pill ${{isMlm ? 'pill-violet' : 'pill-ok'}}" style="font-size:13px;margin:2px">
      "${{e.original}}" &rarr; <strong>"${{e.replacement}}"</strong> (${{isMlm ? 'XLM-RoBERTa MLM' : 'Slide/Dual-ASR'}}, sim=${{num(e.phonetic_similarity, 2)}}${{extra}})
    </span>`;
  }}).join(' ');

  document.getElementById('clip-inspector').innerHTML = `
    <div style="border:1px solid var(--border);border-radius:10px;padding:18px;background:#fff">
      <div><strong>Nguồn:</strong> <code>${{baseMed.source_file}}</code> (${{baseMed.start_seconds}}s – ${{baseMed.end_seconds}}s)</div>
      <div style="color:var(--muted);font-size:14px;margin-top:4px"><strong>Ghi chú:</strong> ${{ann.notes || ''}}</div>
      <audio controls preload="metadata" src="${{DATA.dsa_audio_prefix}}${{baseMed.file}}"></audio>

      <div style="margin-top:8px">
        <strong>Ground-Truth Reference (Bản chuẩn):</strong>
        <div class="transcript-box" style="background:#f8fafc">${{baseMed.reference_canonical}}</div>
      </div>

      <div style="margin-top:14px;padding:12px 14px;background:#ecfdf5;border:1px solid #a7f3d0;border-radius:8px">
        <strong>Các phép hiệu chỉnh tự động áp dụng trên đoạn này (${{(fused.correction_edits || []).length}} phép sửa):</strong>
        <div style="margin-top:6px">${{editPills || '<em style="color:var(--muted)">Không cần sửa</em>'}}</div>
      </div>

      <div class="grid-2" style="margin-top:14px">
        <div>
          <strong>Trước cải thiện: PhoWhisper-medium (Baseline V1)</strong>
          <span class="pill pill-warn">WER: ${{pct(baseMed.scores_canonical.wer)}}</span>
          <span class="pill pill-err">TER: ${{pct(baseMed.scores_canonical.ter)}} (${{baseMed.scores_canonical.matched_term_occurrences}}/${{baseMed.scores_canonical.reference_term_occurrences}})</span>
          <div class="transcript-box">${{baseMed.transcription}}</div>
        </div>
        <div>
          <strong>Sau cải thiện: Slide Fusion + Offline XLM-RoBERTa MLM (Giai đoạn 5)</strong>
          <span class="pill pill-ok">WER: ${{pct(fused.scores_canonical.wer)}}</span>
          <span class="pill pill-ok">TER: ${{pct(fused.scores_canonical.ter)}} (${{fused.scores_canonical.matched_term_occurrences}}/${{fused.scores_canonical.reference_term_occurrences}})</span>
          <div class="transcript-box" style="background:#f0fdf4;border-color:#bbf7d0">${{fused.transcription}}</div>
        </div>
      </div>
    </div>
  `;
}}

renderV3MainTable();
renderTermTable();
renderTop15('keybert', 'weighted_keybert', null);
renderAblationTable();
renderV3ClipBar();
renderClipBar();
</script>
</body>
</html>
"""

    out_v3 = bench_v3_dir / 'REPORT_KLTN_MULTICOURSE_20261204.html'
    out_v3.write_text(build_html('../stt-pilot/dsa-v1/audio/', 'audio/'), encoding='utf-8')

    out_v2 = ablation_dir / 'REPORT_KLTN_V2_20261201.html'
    out_v2.write_text(build_html('../dsa-v1/audio/', '../../benchmark-v3/audio/'), encoding='utf-8')

    out_v1 = scores_v1_dir / 'REPORT_KLTN_20261117.html'
    out_v1.write_text(build_html('../dsa-v1/audio/', '../../benchmark-v3/audio/'), encoding='utf-8')

    print('Saved final Multi-Course HTML report to:', out_v3)
    print('Updated V2 HTML report at:', out_v2)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()

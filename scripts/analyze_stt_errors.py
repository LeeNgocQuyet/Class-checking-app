"""Export real reference-based errors and a blank human-review sheet. No STT run."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

from stt_error_features import analyze


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scores',type=Path)
    parser.add_argument('--variant',required=True)
    parser.add_argument('--reference-view',default='spoken_confirmed')
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--source-manifest',type=Path)
    args = parser.parse_args()
    data = json.loads(args.scores.read_text(encoding='utf-8'))
    matches = [v for v in data['variants'] if v['name']==args.variant and v['status']=='succeeded']
    if len(matches)!=1:
        raise ValueError('Select exactly one successful real hypothesis from the score report')
    score = matches[0]['scores'][args.reference_view]
    result = analyze(score['reference_normalized'],score['hypothesis_normalized'],args.variant)
    if abs(result['wer']-score['wer'])>1e-12:
        raise ValueError('Normalization/alignment differs from the existing score report')
    if (args.output_dir/'review.csv').exists():
        raise ValueError('Review sheet already exists; choose a new output directory to preserve annotations')
    args.output_dir.mkdir(parents=True,exist_ok=True)
    result['source'] = {'score_report':str(args.scores.resolve()),
        'score_report_sha256':hashlib.sha256(args.scores.read_bytes()).hexdigest(),
        'audio_seconds':data['audio_seconds'],'input_sha256':data['input_sha256'],
        'prepared_audio_sha256':data['prepared_audio_sha256'],
        'reference_view':args.reference_view,'reference_sha256':data.get('reference_sha256',{}).get(args.reference_view),
        'model':matches[0]['model'],'model_revision':matches[0]['model_revision']}
    if args.source_manifest:
        manifest=json.loads(args.source_manifest.read_text(encoding='utf-8'))
        if manifest.get('clip_sha256') != data['input_sha256']:
            raise ValueError('Source manifest does not match the scored parent audio')
        start=manifest['source_start_seconds']
        result['source'].update(original_video_file=manifest['source_file'],
            clip_range_in_video_seconds=[start,start+data['audio_seconds']],
            timing_precision='Whole reference clip only; per-word timestamps unavailable')
    (args.output_dir/'error_analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    with (args.output_dir/'errors.jsonl').open('w',encoding='utf-8') as stream:
        for row in result['errors']:
            stream.write(json.dumps(row,ensure_ascii=False)+'\n')
    columns = ['error_id','variant','alignment_type','observed_text','reference_text',
               'hypothesis_left_context','hypothesis_right_context','character_edit_distance',
               'same_tone_pattern','cause_label','audio_reviewed','document_file','document_page','reviewer_notes']
    with (args.output_dir/'review.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=columns);writer.writeheader()
        for row in result['errors']:
            writer.writerow({key:row[key] for key in ['error_id','variant','alignment_type','observed_text','reference_text']} |
                {'hypothesis_left_context':' '.join(row['hypothesis_context']['left']),
                 'hypothesis_right_context':' '.join(row['hypothesis_context']['right']),
                 'character_edit_distance':row['features']['character_edit_distance'],
                 'same_tone_pattern':row['features']['same_tone_pattern'],
                 'cause_label':'','audio_reviewed':'','document_file':'','document_page':'','reviewer_notes':''})
    print(json.dumps({'wer':result['wer'],'S':result['substitutions'],'D':result['deletions'],
        'I':result['insertions'],'review_rows':len(result['errors']),
        'top_pairs':result['substitution_pairs'][:12],
        'rewritten_transcript_created':False},ensure_ascii=True,indent=2))
    print('Saved:',args.output_dir)


if __name__=='__main__':
    main()

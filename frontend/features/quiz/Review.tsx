'use client';
import { useEffect, useRef, useState } from 'react';
import { Check, CheckCheck, Send, Save, Plus, Trash2, Quote, ArrowLeft, ExternalLink } from 'lucide-react';
import { api, labels, time, type Quiz, type Lecture, type Question } from '../../lib/types';

export default function Review({quiz,lecture,onRefresh,onBack}:{quiz:Quiz;lecture:Lecture;onRefresh:()=>Promise<void>;onBack:()=>void}) {
  const [questions,setQuestions]=useState<Question[]>(quiz.questions);
  const [dirty,setDirty]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [source,setSource]=useState<string|null>(null);
  const player=useRef<HTMLMediaElement|null>(null);
  useEffect(()=>{setQuestions(quiz.questions);setDirty(false);},[quiz.id,quiz.revision]);
  const editable=['DRAFT','UNDER_REVIEW','APPROVED'].includes(quiz.status) && quiz.sync_status!=='SYNCING';
  function update(index:number,patch:Partial<Question>) {setQuestions(q=>q.map((v,i)=>i===index?{...v,...patch}:v));setDirty(true);}
  async function action(name:string) {
    setBusy(true);setError('');
    try {
      await api(`/quizzes/${quiz.id}${name==='save'?'':`/${name}`}`,{method:name==='save'?'PUT':'POST',body:JSON.stringify({revision:quiz.revision,...(name==='save'?{questions}:{})})});
      await onRefresh();
    } catch(e) {setError((e as Error).message);} finally {setBusy(false);}
  }
  const segment=lecture.segments.find(s=>s.id===source);
  return <>
    <button className="text-link" onClick={()=>{if(!dirty||confirm('Bỏ các chỉnh sửa chưa lưu?')) onBack();}}><ArrowLeft size={16}/> Tất cả bài giảng</button>
    <div className="page-heading"><div><div className="eyebrow">KHÔNG GIAN KIỂM DUYỆT</div><h1>{quiz.title}</h1><p>{quiz.course} <span className="dot">·</span> Phiên bản {quiz.revision} <span className="dot">·</span> {questions.length} câu hỏi</p></div><span className={`badge ${quiz.status.toLowerCase()}`}>{labels[quiz.status]||quiz.status}</span></div>
    {quiz.demo && <div className="notice">Dữ liệu minh họa cố định · Không phải kết quả AI từ bản ghi của bạn.</div>}
    <div className="review-toolbar"><span><CheckCheck size={18}/> Giảng viên quyết định nội dung cuối cùng</span><div className="button-row">
      {editable && <button onClick={()=>action('save')} disabled={!dirty||busy}><Save size={16}/> Lưu chỉnh sửa</button>}
      {quiz.status==='DRAFT' && <button className="primary" disabled={dirty||busy} onClick={()=>action('review')}>Bắt đầu duyệt</button>}
      {quiz.status==='UNDER_REVIEW' && <><button disabled={dirty||busy} onClick={()=>action('reject')}>Trả về bản nháp</button><button className="primary" disabled={dirty||busy} onClick={()=>action('approve')}><Check size={16}/> Phê duyệt</button></>}
      {quiz.status==='APPROVED' && <button className="primary" disabled={dirty||busy||quiz.sync_status==='SYNCING'} onClick={()=>action('publish')}><Send size={16}/> {busy?'Đang gửi…':'Xuất bản sang portal'}</button>}
      {quiz.status==='PUBLISHED' && <><a className="button" href="/portal" target="_blank">Xem portal <ExternalLink size={15}/></a><button disabled={busy} onClick={()=>action('close')}>Đóng quiz</button></>}
    </div></div>
    {dirty && <div className="notice">Có thay đổi chưa lưu. Sửa nội dung đã phê duyệt sẽ yêu cầu duyệt lại.</div>}
    {(error||quiz.error) && <div className="error" role="alert">{error||quiz.error}</div>}
    <div className="review-grid"><div className="question-list">{questions.map((q,index)=><article className="question-card" key={index}>
      <div className="question-head"><span className="eyebrow">CÂU {String(index+1).padStart(2,'0')}</span><div className="button-row"><select aria-label={`Độ khó câu ${index+1}`} disabled={!editable||busy} value={q.difficulty} onChange={e=>update(index,{difficulty:e.target.value as Question['difficulty']})}><option value="easy">Dễ</option><option value="medium">Trung bình</option><option value="hard">Khó</option></select>{editable&&<button className="icon-button" aria-label={`Xóa câu ${index+1}`} disabled={busy||questions.length<=1} onClick={()=>{setQuestions(v=>v.filter((_,i)=>i!==index));setDirty(true);}}><Trash2 size={16}/></button>}</div></div>
      <textarea className="question-title" aria-label={`Nội dung câu ${index+1}`} value={q.text} disabled={!editable||busy} onChange={e=>update(index,{text:e.target.value})}/>
      <div className="options">{q.options.map((option,i)=><label className={`option ${q.correct_index===i?'correct':''}`} key={i}><input type="radio" name={`correct-${index}`} aria-label={`Đáp án đúng ${String.fromCharCode(65+i)} câu ${index+1}`} checked={q.correct_index===i} disabled={!editable||busy} onChange={()=>update(index,{correct_index:i})}/><span>{String.fromCharCode(65+i)}</span><input aria-label={`Lựa chọn ${String.fromCharCode(65+i)} câu ${index+1}`} value={option} disabled={!editable||busy} onChange={e=>update(index,{options:q.options.map((v,j)=>j===i?e.target.value:v)})}/>{q.correct_index===i&&<Check size={16}/>}</label>)}</div>
      <label className="field explanation">Giải thích<textarea value={q.explanation} disabled={!editable||busy} onChange={e=>update(index,{explanation:e.target.value})}/></label>
      <div className="sources"><Quote size={14}/><span>Nguồn bài giảng</span>{q.source_ids.map(id=>{const s=lecture.segments.find(s=>s.id===id);return <button key={id} onClick={()=>{setSource(id);if(player.current&&s){player.current.currentTime=s.start;void player.current.play().catch(()=>{});}}}>{s?`${time(s.start)} – ${time(s.end)}`:id}</button>;})}</div>
      {editable&&<details className="source-picker"><summary>Thay đổi đoạn nguồn</summary>{lecture.segments.map(s=><label key={s.id}><input type="checkbox" checked={q.source_ids.includes(s.id)} onChange={e=>update(index,{source_ids:e.target.checked?[...q.source_ids,s.id]:q.source_ids.filter(id=>id!==s.id)})}/>{time(s.start)} · {s.text}</label>)}</details>}
    </article>)}{editable && <button className="add-question" disabled={busy||questions.length>=20} onClick={()=>{setQuestions(v=>[...v,{text:'Câu hỏi mới',options:['Lựa chọn A','Lựa chọn B','Lựa chọn C','Lựa chọn D'],correct_index:0,explanation:'Nhập lời giải và kiểm tra nguồn.',difficulty:'medium',source_ids:[lecture.segments[0].id]}]);setDirty(true);}}><Plus size={18}/> Thêm câu hỏi thủ công</button>}</div>
    <aside className="source-panel"><div className="eyebrow">ĐỐI CHIẾU NỘI DUNG</div><h3>Transcript bài giảng</h3><p>Kiểm tra nguồn có thực sự hỗ trợ câu trả lời trước khi phê duyệt.</p>{lecture.media_name && <audio controls src={`/api/lectures/${lecture.id}/media`} ref={player as React.RefObject<HTMLAudioElement>}/>}{segment&&<div className="source-focus"><Quote size={20}/><p>{segment.text}</p><small>{time(segment.start)} – {time(segment.end)}</small></div>}<div className="transcript-list">{lecture.segments.map(s=><button className={source===s.id?'active':''} key={s.id} onClick={()=>setSource(s.id)}><span>{time(s.start)}</span><p>{s.text}</p></button>)}</div></aside></div>
  </>;
}

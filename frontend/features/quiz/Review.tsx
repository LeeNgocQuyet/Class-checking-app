'use client';
import { vi } from '@/content/vi';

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
    <button className="text-link" onClick={()=>{if(!dirty||confirm(vi.review.discardChanges)) onBack();}}><ArrowLeft size={16}/> {vi.review.backToLectures}</button>
    <div className="page-heading"><div><div className="eyebrow">{vi.review.eyebrow}</div><h1>{quiz.title}</h1><p>{quiz.course} <span className="dot">·</span> {vi.review.revision(quiz.revision)} <span className="dot">·</span> {vi.review.questionCount(questions.length)}</p></div><span className={`badge ${quiz.status.toLowerCase()}`}>{labels[quiz.status]||quiz.status}</span></div>
    {quiz.demo && <div className="notice">{vi.review.demoNotice}</div>}
    <div className="review-toolbar"><span><CheckCheck size={18}/> {vi.review.teacherDecision}</span><div className="button-row">
      {editable && <button onClick={()=>action('save')} disabled={!dirty||busy}><Save size={16}/> {vi.review.save}</button>}
      {quiz.status==='DRAFT' && <button className="primary" disabled={dirty||busy} onClick={()=>action('review')}>{vi.review.startReview}</button>}
      {quiz.status==='UNDER_REVIEW' && <><button disabled={dirty||busy} onClick={()=>action('reject')}>{vi.review.reject}</button><button className="primary" disabled={dirty||busy} onClick={()=>action('approve')}><Check size={16}/> {vi.review.approve}</button></>}
      {quiz.status==='APPROVED' && <button className="primary" disabled={dirty||busy||quiz.sync_status==='SYNCING'} onClick={()=>action('publish')}><Send size={16}/> {busy?vi.review.sending:vi.review.publish}</button>}
      {quiz.status==='PUBLISHED' && <><a className="button" href="/portal" target="_blank">{vi.review.portal} <ExternalLink size={15}/></a><button disabled={busy} onClick={()=>action('close')}>{vi.review.close}</button></>}
    </div></div>
    {dirty && <div className="notice">{vi.review.unsavedChanges}</div>}
    {(error||quiz.error) && <div className="error" role="alert">{error||quiz.error}</div>}
    <div className="review-grid"><div className="question-list">{questions.map((q,index)=><article className="question-card" key={index}>
      <div className="question-head"><span className="eyebrow">{vi.review.questionLabel(index+1)}</span><div className="button-row"><select aria-label={vi.review.difficultyLabel(index+1)} disabled={!editable||busy} value={q.difficulty} onChange={e=>update(index,{difficulty:e.target.value as Question['difficulty']})}><option value="easy">{vi.review.easy}</option><option value="medium">{vi.review.medium}</option><option value="hard">{vi.review.hard}</option></select>{editable&&<button className="icon-button" aria-label={vi.review.deleteLabel(index+1)} disabled={busy||questions.length<=1} onClick={()=>{setQuestions(v=>v.filter((_,i)=>i!==index));setDirty(true);}}><Trash2 size={16}/></button>}</div></div>
      <textarea className="question-title" aria-label={vi.review.questionTextLabel(index+1)} value={q.text} disabled={!editable||busy} onChange={e=>update(index,{text:e.target.value})}/>
      <div className="options">{q.options.map((option,i)=><label className={`option ${q.correct_index===i?'correct':''}`} key={i}><input type="radio" name={`correct-${index}`} aria-label={vi.review.correctAnswerLabel(String.fromCharCode(65+i),index+1)} checked={q.correct_index===i} disabled={!editable||busy} onChange={()=>update(index,{correct_index:i})}/><span>{String.fromCharCode(65+i)}</span><input aria-label={vi.review.optionLabel(String.fromCharCode(65+i),index+1)} value={option} disabled={!editable||busy} onChange={e=>update(index,{options:q.options.map((v,j)=>j===i?e.target.value:v)})}/>{q.correct_index===i&&<Check size={16}/>}</label>)}</div>
      <label className="field explanation">{vi.review.explanation}<textarea value={q.explanation} disabled={!editable||busy} onChange={e=>update(index,{explanation:e.target.value})}/></label>
      <div className="sources"><Quote size={14}/><span>{vi.review.sources}</span>{q.source_ids.map(id=>{const s=lecture.segments.find(s=>s.id===id);return <button key={id} onClick={()=>{setSource(id);if(player.current&&s){player.current.currentTime=s.start;void player.current.play().catch(()=>{});}}}>{s?`${time(s.start)} – ${time(s.end)}`:id}</button>;})}</div>
      {editable&&<details className="source-picker"><summary>{vi.review.changeSources}</summary>{lecture.segments.map(s=><label key={s.id}><input type="checkbox" checked={q.source_ids.includes(s.id)} onChange={e=>update(index,{source_ids:e.target.checked?[...q.source_ids,s.id]:q.source_ids.filter(id=>id!==s.id)})}/>{time(s.start)} · {s.text}</label>)}</details>}
    </article>)}{editable && <button className="add-question" disabled={busy||questions.length>=20} onClick={()=>{setQuestions(v=>[...v,{text:vi.review.newQuestion,options:[vi.review.optionA,vi.review.optionB,vi.review.optionC,vi.review.optionD],correct_index:0,explanation:vi.review.newExplanation,difficulty:'medium',source_ids:[lecture.segments[0].id]}]);setDirty(true);}}><Plus size={18}/> {vi.review.addQuestion}</button>}</div>
    <aside className="source-panel"><div className="eyebrow">{vi.review.sourceEyebrow}</div><h3>{vi.review.transcript}</h3><p>{vi.review.sourceHint}</p>{lecture.media_name && <audio controls src={`/api/lectures/${lecture.id}/media`} ref={player as React.RefObject<HTMLAudioElement>}/>}{segment&&<div className="source-focus"><Quote size={20}/><p>{segment.text}</p><small>{time(segment.start)} – {time(segment.end)}</small></div>}<div className="transcript-list">{lecture.segments.map(s=><button className={source===s.id?'active':''} key={s.id} onClick={()=>setSource(s.id)}><span>{time(s.start)}</span><p>{s.text}</p></button>)}</div></aside></div>
  </>;
}

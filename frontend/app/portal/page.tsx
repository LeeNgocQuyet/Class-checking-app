'use client';
import { vi } from '@/content/vi';

import { useEffect, useState } from 'react';
import { BookOpen, ArrowLeft, CheckCircle2 } from 'lucide-react';
import { api, type Quiz } from '../../lib/types';
export default function Portal() {
  const [quizzes,setQuizzes]=useState<Quiz[]>([]);const [error,setError]=useState('');const [loaded,setLoaded]=useState(false);
  useEffect(()=>{const load=()=>api<Quiz[]>('/demo-portal/quizzes').then(q=>{setQuizzes(q);setError('');setLoaded(true);}).catch(()=>{setError(vi.portal.unavailable);setLoaded(true);});void load();const timer=setInterval(load,4000);return()=>clearInterval(timer);},[]);
  return <main className="portal-shell"><a className="brand" href="/"><span className="brand-icon"><BookOpen size={22}/></span>{vi.common.brandName}<span>{vi.common.brandSuffix}</span></a><div className="page-heading"><div><div className="eyebrow">{vi.portal.eyebrow}</div><h1>{vi.portal.title}</h1><p>{vi.portal.description}</p></div><a className="button" href="/"><ArrowLeft size={16}/> {vi.common.workspace}</a></div><div className="notice">{vi.portal.demoNotice}</div>{error&&<div className="error">{error}</div>}{quizzes.length===0?<div className="panel empty"><BookOpen size={32}/><h3>{loaded?vi.portal.emptyTitle:vi.common.loading}</h3><p>{vi.portal.emptyDescription}</p></div>:<div className="portal-grid">{quizzes.map(q=><article className="panel portal-card" key={q.id}><span className="badge published"><CheckCircle2 size={12} style={{display:'inline',marginRight:5}}/> {vi.portal.received}</span><h3>{q.title}</h3><p>{q.course} · {vi.portal.quizSummary(q.questions.length,q.revision)}</p>{q.demo&&<div className="notice">{vi.portal.demoContent}</div>}<div className="portal-questions">{q.questions.map((question,i)=><details key={i}><summary>{i+1}{vi.portal.questionSeparator} {question.text}</summary><ol type="A">{question.options.map((o,j)=><li key={j} className={question.correct_index===j?'answer':''}>{o}{question.correct_index===j?vi.portal.correctMark:''}</li>)}</ol><p>{question.explanation}</p></details>)}</div><small>{vi.portal.idLabel} {q.id}</small></article>)}</div>}</main>;
}

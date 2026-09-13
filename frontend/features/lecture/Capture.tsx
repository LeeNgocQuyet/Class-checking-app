'use client';
import { useEffect, useRef, useState } from 'react';
import { Mic, Square, Radio, Download } from 'lucide-react';
import { time } from '../../lib/types';

export default function Capture({onCapture, onActive, disabled}: {onCapture:(file: File)=>void; onActive:(active:boolean)=>void; disabled:boolean}) {
  const [recording,setRecording] = useState(false);
  const [preparing,setPreparing] = useState(false);
  const [seconds,setSeconds] = useState(0);
  const [error,setError] = useState('');
  const [includeMic,setIncludeMic] = useState(true);
  const [download,setDownload] = useState('');
  const recorder = useRef<MediaRecorder|null>(null);
  const streams = useRef<MediaStream[]>([]);
  const context = useRef<AudioContext|null>(null);
  const mounted = useRef(true);
  const downloadRef = useRef('');
  const captureCallback = useRef(onCapture);
  useEffect(()=>{captureCallback.current=onCapture;},[onCapture]);
  function cleanup() { streams.current.forEach(s=>s.getTracks().forEach(t=>t.stop())); streams.current=[]; void context.current?.close(); context.current=null; }
  function stop() { if(recorder.current?.state === 'recording') recorder.current.stop(); }
  useEffect(()=>{ mounted.current=true; return ()=>{mounted.current=false; stop(); cleanup(); if(downloadRef.current) URL.revokeObjectURL(downloadRef.current);}; },[]);
  useEffect(()=>{ if(!recording) return; const timer=setInterval(()=>setSeconds(s=>s+1),1000); return ()=>clearInterval(timer); },[recording]);
  useEffect(()=>{ if(!recording) return; const warn=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue='';}; window.addEventListener('beforeunload',warn);return()=>window.removeEventListener('beforeunload',warn); },[recording]);
  useEffect(()=>{ if(seconds>=600 && recording) stop(); },[seconds,recording]);
  async function start() {
    setError(''); setPreparing(true); onActive(true);
    try {
      if(!navigator.mediaDevices?.getDisplayMedia) throw new Error('Cần Chrome trên localhost hoặc HTTPS để thu tab.');
      const display = await navigator.mediaDevices.getDisplayMedia({ video:true, audio:true });
      streams.current.push(display);
      if(!display.getAudioTracks().length) throw new Error('Chưa có âm thanh tab. Chọn tab Google Meet và bật “Share tab audio”.');
      const audioContext = new AudioContext(); context.current=audioContext;
      await audioContext.resume();
      const destination = audioContext.createMediaStreamDestination();
      audioContext.createMediaStreamSource(new MediaStream(display.getAudioTracks())).connect(destination);
      if(includeMic) {
        const mic = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true}});
        streams.current.push(mic);
        audioContext.createMediaStreamSource(mic).connect(destination);
      }
      const mime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus' : 'audio/webm';
      const mediaRecorder = new MediaRecorder(destination.stream,{mimeType:mime});
      recorder.current=mediaRecorder;
      const chunks: BlobPart[]=[];
      mediaRecorder.ondataavailable = e=>{if(e.data.size) chunks.push(e.data);};
      mediaRecorder.onstop = ()=>{
        cleanup();
        if(!mounted.current) return;
        setRecording(false);
        onActive(false);
        const blob = new Blob(chunks,{type:mime});
        if(!blob.size) {setError('Không có dữ liệu thu âm. Hãy thử lại.');return;}
        if(downloadRef.current) URL.revokeObjectURL(downloadRef.current);
        const url=URL.createObjectURL(blob);downloadRef.current=url;setDownload(url);
        captureCallback.current(new File([blob],`meet-${Date.now()}.webm`,{type:mime}));
      };
      display.getVideoTracks()[0].onended=stop;
      mediaRecorder.start(1000);setSeconds(0);setRecording(true);
    } catch(e) { cleanup();onActive(false);setError(e instanceof Error ? e.message:'Không thể bắt đầu thu.'); }
    finally {setPreparing(false);}
  }
  return <div className="capture-box">
    <div className={`capture-symbol ${recording?'recording':''}`}><Radio size={28}/></div>
    <h3>{recording ? `Đang thu · ${time(seconds)}`:'Kết nối nội dung từ Google Meet'}</h3>
    <p>Chọn tab Meet trong Chrome và bật chia sẻ âm thanh. Bản demo xử lý sau khi dừng thu, tối đa 10 phút.</p>
    <label className="check"><input type="checkbox" checked={includeMic} onChange={e=>setIncludeMic(e.target.checked)} disabled={recording||preparing}/><Mic size={16}/> Thu thêm microphone của tôi</label>
    <small>Dùng tai nghe để hạn chế tiếng vọng. Hãy thông báo cho người tham gia trước khi thu.</small>
    {recording ? <button className="danger" onClick={stop}><Square size={16}/> Dừng và xử lý</button> : <button className="primary" onClick={start} disabled={disabled||preparing}>{preparing?'Đang chọn nguồn…':'Bắt đầu thu buổi học'}</button>}
    {error && <div className="error" role="alert">{error}</div>}
    {download && <a className="text-link" href={download} download="meet-recording.webm"><Download size={15}/> Lưu bản ghi dự phòng</a>}
  </div>;
}

import {workspaceApi,uploadSourceFile,type SourceImportJob} from './workspaceApi';
export type Caption={second:number;text:string};
export function mergeCaptions(cues:Caption[]){
 const out:Caption[]=[];for(const c of [...cues].sort((a,b)=>a.second-b.second)){const text=c.text.trim();if(!text)continue;const last=out.at(-1);if(last?.second===c.second)last.text+=' '+text;else out.push({second:c.second,text});}return out;
}
export function parseCaptions(raw:string):Caption[]{
 const cues:Caption[]=[];let at:number|null=null,text:string[]=[];
 function flush(){if(at!=null&&text.length)cues.push({second:at,text:text.join(' ')});text=[];}
 for(const line of raw.replace(/^\uFEFF/,'').split(/\r?\n/)){const s=line.trim();if(!s){flush();at=null;continue;}
  if(/^WEBVTT|^NOTE\b/.test(s)||(at==null&&/^\d+$/.test(s)))continue;
  const m=s.match(/^(?:(\d+):)?(\d{1,3}):(\d{2})(?:[.,]\d+)?(?:\s*-->.*|\s+(.*)|$)/);
  if(m){flush();at=Number(m[1]||0)*3600+Number(m[2])*60+Number(m[3]);if(m[4])text.push(m[4]);}
  else if(at!=null)text.push(s.replace(/<[^>]*>/g,''));else throw Error('字幕每段需有时间，如 00:20 把销售额放入值区域。');
 }flush();const result=mergeCaptions(cues);if(raw.trim()&&!result.length)throw Error('没有读到带时间的字幕文字');return result;
}
export async function uploadNoteOriginal(setId:string,file:File,status:(s:string)=>void,active:()=>boolean,key:string){
 if(file.size>30*1024*1024||!file.size)throw Error('单个文件须有内容且不超过 30 MB。');
 const path='/study-sets/'+setId;status('正在上传原文件…');
 let job=await uploadSourceFile(path,file,{title:file.name,filename:file.name,keep_original:true},key);
 for(;;){if(!active())throw Error('导入已离开，资料库可查看已提交的任务。');if(job.status==='succeeded'&&job.result?.source)return job.result.source;
 if(job.status==='failed'||job.status==='cancelled')throw Error((typeof job.error==='string'?job.error:job.error?.message)||'文件未能导入，请重新选择。');status(job.progress?.label||'正在保存原文件…');await new Promise(r=>setTimeout(r,550));job=await workspaceApi<SourceImportJob>('/operations/'+job.id);}
}
export async function transcribe(file:File,setId:string,from:number,to:number,active:()=>boolean,report:(s:string)=>void){
 if(file.size>30*1024*1024)throw Error('单个文件最多 30 MB，请选择所需片段。');
 const ctx=new AudioContext();let sound:AudioBuffer;
 try{sound=await ctx.decodeAudioData(await file.arrayBuffer());}catch{throw Error('浏览器无法解码该音轨，可导入 SRT/VTT 字幕或使用 WAV 录音。');}finally{await ctx.close();}
 const begin=Math.max(0,Math.floor(from)),end=to>0?Math.min(sound.duration,to):sound.duration;
 if(end<=begin)throw Error('结束时间必须晚于开始时间。');
 const all:Caption[]=[];
 for(let start=begin;start<end;start+=15){
  if(!active())throw Error('转写已停止');report('正在本机转写 '+Math.floor(start)+' / '+Math.ceil(end)+' 秒…');
  const length=Math.min(15,end-start),offline=new OfflineAudioContext(1,Math.ceil(16000*length),16000),source=offline.createBufferSource();source.buffer=sound;source.connect(offline.destination);source.start(0,start,length);
  const samples=(await offline.startRendering()).getChannelData(0),bytes=new Uint8Array(samples.length*2),view=new DataView(bytes.buffer);
  for(let i=0;i<samples.length;i++)view.setInt16(i*2,Math.round(Math.max(-1,Math.min(1,samples[i]))*32767),true);
  let raw='';for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
  const part=await workspaceApi<Caption[]>('/study-sets/'+setId+'/note-transcription','POST',{pcm:btoa(raw)});all.push(...part.map(v=>({...v,second:start+v.second})));
 }
 if(!all.length)throw Error('未识别到语音。可试听后补充字幕或手动记录。');return mergeCaptions(all);
}

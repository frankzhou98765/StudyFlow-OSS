import {AudioLines,BookOpen,FileText,Image,MessagesSquare,Presentation,Video} from 'lucide-vue-next';
import type {NotePassage,NoteSource} from './noteTypes';
import type {ResearchSource} from './workspaceApi';
export function sourceKind(s?:ResearchSource){
  if(s?.kind==='audio')return {label:'录音',icon:AudioLines};
  if(s?.kind==='video')return {label:'视频',icon:Video};
  if(s?.kind==='chat')return {label:'对话',icon:MessagesSquare};
  if(/\.pptx$/i.test(s?.filename||''))return {label:'课件',icon:Presentation};
  if(/\.pdf$/i.test(s?.filename||'')||s?.pages?.length&&!s.pages[0].ocr)return {label:'课本',icon:BookOpen};
  if(/\.(png|jpe?g|webp)$/i.test(s?.filename||''))return {label:'图片',icon:Image};
  return {label:'原文',icon:FileText};
}
export function clock(seconds:number){
  const s=Math.max(0,Math.floor(seconds));const min=Math.floor(s/60);
  return (min>=60?Math.floor(min/60)+':':'')+String(min%60).padStart(2,'0')+':'+String(s%60).padStart(2,'0');
}
export function position(link:NoteSource,source?:ResearchSource){
  if(link.second!=null)return clock(link.second);
  if(link.page)return '第 '+link.page+(/\.pptx$/i.test(source?.filename||'')?' 张':' 页');
  return link.quote||link.offset!=null?'引用选段':source?.kind==='chat'?'原消息':'查看原文';
}
export const bareLink=(source_id:string):NoteSource=>({source_id,page:null,quote:''});
export function sameAnchor(a:NoteSource,b:NoteSource){
  return a.source_id===b.source_id&&(a.page??null)===(b.page??null)&&(a.second??null)===(b.second??null)&&(a.offset??null)===(b.offset??null)&&a.quote===b.quote;
}
export function noteParagraphs(body:string,passages:NotePassage[]=[]){
  const byText=new Map<string,number[][]>();
  for(const p of passages){
    const matches=byText.get(p.text)||[];
    matches.push(p.refs);byText.set(p.text,matches);
  }
  return body.split(/\r?\n/).filter(text=>text.trim()).map(text=>({text,refs:byText.get(text)?.shift()||[]}));
}

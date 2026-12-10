<script setup lang="ts">
import {computed,ref,watch,onBeforeUnmount} from 'vue';
import {ArrowLeft,ArrowRight,Quote} from 'lucide-vue-next';
import ReadingDrawer from './ReadingDrawer.vue';
import {workspaceApi} from '../workspaceApi';
import type {NoteMaterial,NoteSource} from '../noteTypes';
import {clock,sourceKind} from '../noteSources';
const props=defineProps<{setId:string;link:NoteSource;allowSelect?:boolean;returnLabel?:string}>();
const emit=defineEmits<{close:[];select:[link:NoteSource]}>();
const record=ref<NoteMaterial|null>(null),error=ref(''),index=ref(0),picked=ref(''),offset=ref<number|null>(null),player=ref<HTMLMediaElement>(),paper=ref<HTMLElement>();
const playBili=ref(false);const embed=computed(()=>{if(!playBili.value||!external.value)return '';const u=new URL(external.value),id=u.pathname.match(/^\/video\/(BV[\da-z]+|av\d+)/i)?.[1];if(!id||u.hostname!=='www.bilibili.com')return '';const p=new URLSearchParams({p:u.searchParams.get('p')||'1',t:String(currentSecond.value),autoplay:'1'});p.set(id.startsWith('BV')?'bvid':'aid',id.startsWith('BV')?id:id.slice(2));return 'https://player.bilibili.com/player.html?'+p;});
let seq=0,pendingSeek:number|null=null;
const fileUrl=computed(()=>'/api/v1/study-sets/'+encodeURIComponent(props.setId)+'/note-materials/'+encodeURIComponent(props.link.source_id)+'/original');
const s=computed(()=>record.value?.source),kind=computed(()=>sourceKind(s.value)),timed=computed(()=>s.value?.kind==='video'||s.value?.kind==='audio');
const units=computed(()=>{const m=record.value;if(!m)return [];const chars=Array.from(m.content);
  if(m.cues.length)return m.cues.map(c=>({...c,label:clock(c.second),page:null as number|null,text:chars.slice(c.start,c.end).join('')}));
  if(m.source.pages?.length)return m.source.pages.map(c=>({...c,label:'第 '+c.page+(/\.pptx$/i.test(m.source.filename||'')?' 张':' 页'),second:null as number|null,text:chars.slice(c.start,c.end).join('')}));
  if(m.messages.length)return m.messages.map(c=>({...c,label:'消息 '+c.message,page:null as number|null,second:null as number|null,text:chars.slice(c.start,c.end).join('')}));
  let start=0;const rows=m.content.split('\n').map((text,i)=>{const unit={start,end:start+Array.from(text).length,label:'第 '+(i+1)+' 段',page:null as number|null,second:null as number|null,text};start=unit.end+1;return unit;});
  const q=props.link.quote;
  if(q?.includes('\n')){
    const found=m.content.indexOf(q),at=props.link.offset??(found<0?-1:Array.from(m.content.slice(0,found)).length);
    if(at>=0){const first=rows.findIndex(row=>row.start<=at&&at<=row.end),end=at+Array.from(q).length,last=rows.findIndex(row=>row.start<end&&end<=row.end);
      if(first>=0&&last>first){const a=rows[first],b=rows[last];rows.splice(first,last-first+1,{...a,end:b.end,label:'第 '+(first+1)+'–'+(last+1)+' 段',text:chars.slice(a.start,b.end).join('')});}}
  }
  return rows.filter(row=>row.text.trim());
});
const unit=computed(()=>units.value[index.value]);const original=computed(()=>!!(s.value?.has_original||s.value?.original_id));
const currentSecond=computed(()=>unit.value?.second??props.link.second??0);
const external=computed(()=>{if(!s.value?.url)return '';try{const u=new URL(s.value.url);if(!['http:','https:'].includes(u.protocol))return '';if(timed.value)u.searchParams.set('t',String(currentSecond.value));return u.href;}catch{return '';}});
const highlight=computed(()=>{const text=unit.value?.text||'',q=picked.value||props.link.quote;if(!q)return [text,'',''];
 const start=offset.value??props.link.offset;const at=start!=null&&unit.value?Array.from(text).slice(0,Math.max(0,start-unit.value.start)).join('').length:text.indexOf(q);
 return at<0||text.slice(at,at+q.length)!==q?[text,'','']:[text.slice(0,at),q,text.slice(at+q.length)];});
async function read(){const ticket=++seq;playBili.value=false;record.value=null;error.value='';picked.value='';offset.value=null;
 try{const result=await workspaceApi<NoteMaterial>('/study-sets/'+props.setId+'/note-materials/'+props.link.source_id);if(ticket!==seq)return;record.value=result;
 const link=props.link;let i=units.value.findIndex(u=>link.second!=null?u.second===link.second:link.page!=null?u.page===link.page:link.offset!=null?u.start<=link.offset&&link.offset<u.end:!!link.quote&&u.text.includes(link.quote));index.value=Math.max(0,i);pendingSeek=link.second??unit.value?.second??0;
 }catch(e){if(ticket===seq)error.value=(e as Error).message;}}
watch(()=>[props.setId,props.link] as const,read,{immediate:true});onBeforeUnmount(()=>{seq++;player.value?.pause();});
function seek(){if(!player.value||pendingSeek==null)return;try{player.value.currentTime=pendingSeek;pendingSeek=null;}catch{}}
function selectUnit(i:number){index.value=i;picked.value='';offset.value=null;if(unit.value?.second!=null){pendingSeek=unit.value.second;seek();}}
function sync(){const m=player.value;if(!m||m.seeking||m.paused||pendingSeek!=null||!record.value?.cues.length)return;
 const i=record.value.cues.findIndex(u=>u.second>m.currentTime);index.value=i<0?record.value.cues.length-1:Math.max(0,i-1);}
function pickText(){const sel=window.getSelection();if(!sel||!sel.rangeCount||!paper.value||!unit.value)return;const range=sel.getRangeAt(0);if(!paper.value.contains(range.commonAncestorContainer)||range.collapsed)return;const before=range.cloneRange();before.selectNodeContents(paper.value);before.setEnd(range.startContainer,range.startOffset);const text=range.toString();if(text.length>5000){error.value='选段最多 5000 字';return;}picked.value=text;offset.value=unit.value.start+Array.from(before.toString()).length;}
function choose(close:()=>void){const u=unit.value;const quote=picked.value||Array.from(u?.text||'').slice(0,5000).join('');
 emit('select',{source_id:props.link.source_id,quote,page:u?.page??null,...(quote&&u?{offset:offset.value??u.start}:{}),...(timed.value?{second:u?.second??Math.floor(player.value?.currentTime||currentSecond.value)}:{})});close();}
</script>
<template><ReadingDrawer class="note-peek" :open="true" external-trigger :title="s?.title||'查看出处'" :icon="kind.icon" :close-label="returnLabel||'返回笔记'" @closed="emit('close')">
 <p v-if="error" role="alert" class="workspace-error">{{error}} <button type="button" class="text-link" @click="read">重新读取</button></p><p v-if="!record&&!error" role="status">正在定位原文…</p>
 <template v-if="record&&s"><div class="peek-location"><component :is="kind.icon" :size="16"/>{{kind.label}}<b>{{unit?.label||(timed?clock(currentSecond):'来源资料')}}</b></div>
 <video v-if="original&&s.kind==='video'" ref="player" :src="fileUrl" controls playsinline preload="metadata" @loadedmetadata="seek" @timeupdate="sync"></video>
 <audio v-if="original&&s.kind==='audio'" ref="player" :src="fileUrl" controls preload="metadata" @loadedmetadata="seek" @timeupdate="sync"></audio>
 <img v-if="original&&s.mime?.startsWith('image/')" :src="fileUrl" :alt="s.title">
 <button v-if="!original&&s.kind==='video'&&external.startsWith('https://www.bilibili.com/video/')&&!playBili" class="button primary" type="button" @click="playBili=true">在此播放 {{clock(currentSecond)}}</button><iframe v-if="embed" :src="embed" title="哔哩哔哩原片播放器" class="bili-player" allow="fullscreen; autoplay" sandbox="allow-scripts allow-same-origin allow-presentation" referrerpolicy="strict-origin-when-cross-origin"></iframe>
 <a v-if="external" :href="external" target="_blank" rel="noopener noreferrer" class="button secondary">{{timed?'打开原视频 '+clock(currentSecond):'打开来源网页'}}</a>
 <a v-if="original&&!timed&&!s.mime?.startsWith('image/')" :href="fileUrl+(unit?.page?'#page='+unit.page:'')" target="_blank" rel="noopener" class="text-link">打开原文件</a>
 <div v-if="units.length>1&&!timed" class="unit-nav"><button type="button" class="icon-button" :disabled="index===0" aria-label="上一处原文" @click="selectUnit(index-1)"><ArrowLeft :size="16"/></button><select aria-label="定位原文" :value="index" @change="selectUnit(Number(($event.target as HTMLSelectElement).value))"><option v-for="(u,i) in units" :key="i" :value="i">{{u.label}}</option></select><button type="button" class="icon-button" :disabled="index===units.length-1" aria-label="下一处原文" @click="selectUnit(index+1)"><ArrowRight :size="16"/></button></div>
 <article v-if="unit" class="excerpt-paper"><small>{{unit.label}}</small><p ref="paper" @mouseup="pickText" @touchend="pickText" @keyup="pickText">{{highlight[0]}}<mark v-if="highlight[1]">{{highlight[1]}}</mark>{{highlight[2]}}</p></article>
 <p v-if="!unit" class="notes-muted">{{timed?'当前资料尚无字幕或转写。可以播放原片，记录时间点。':'可查看保存的原文件。'}}</p>
 <nav v-if="timed&&units.length" aria-label="分段字幕" class="cue-nav"><button v-for="(u,i) in units" :key="u.start" type="button" :aria-pressed="i===index" @click="selectUnit(i)"><time>{{u.label}}</time><span>{{u.text}}</span></button></nav>
 </template><template #actions="{close}"><button v-if="allowSelect&&record" type="button" class="button primary" @click="choose(close)"><Quote :size="15"/>将选段加入笔记</button></template>
</ReadingDrawer></template>
<style scoped>
.bili-player{width:100%;aspect-ratio:16/9;border:0;border-radius:9px}.peek-location,.unit-nav{display:flex;align-items:center;gap:9px;color:var(--success);font-size:14px;margin-bottom:15px}.peek-location b{font-variant-numeric:tabular-nums}.unit-nav{justify-content:space-between;margin-top:15px}.unit-nav select{padding:7px;background:var(--surface);color:var(--text);border:1px solid var(--border);border-radius:6px}.note-peek video,.note-peek img{max-width:100%;width:100%;border-radius:10px;max-height:48dvh;object-fit:contain}.note-peek audio{width:100%}.excerpt-paper{border:1px solid var(--border);border-radius:10px;margin:15px 0;padding:16px;background:var(--surface-muted)}.excerpt-paper small{color:var(--muted)}.excerpt-paper p{white-space:pre-wrap;overflow-wrap:anywhere;font-size:15px;line-height:1.85;margin:10px 0}.excerpt-paper mark{color:#403417;background:#f2dea2}.cue-nav{display:grid;gap:5px}.cue-nav button{display:flex;gap:12px;align-items:baseline;text-align:left;min-height:44px;padding:9px;border:1px solid transparent;border-radius:7px;color:var(--text)}.cue-nav time{font-variant-numeric:tabular-nums;color:var(--success);font-weight:600}.cue-nav button[aria-pressed=true]{background:var(--success-soft);border-color:var(--border)}.cue-nav button:hover{background:var(--surface-muted)}.note-peek :deep(.reading-drawer-foot){display:flex;justify-content:flex-end;gap:7px}@media(max-width:700px){.note-peek :deep(.reading-drawer){inset:auto 0 0;height:88dvh;width:100%;border-radius:16px 16px 0 0;--drawer-away:translateY(100%)}}
</style>

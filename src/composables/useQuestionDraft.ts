import {effectScope,onScopeDispose,ref,watch,type Ref,type EffectScope} from 'vue';
import {userStorage,userStorageKey} from '../userStorage';
import type {ChatQuestion} from '../workspaceApi';

export type QuestionDraft=Record<string,{ids:string[];custom:string}>;
type Entry={value:Ref<QuestionDraft>;users:number;scope:EffectScope;storage:(event:StorageEvent)=>void};
const entries=new Map<string,Entry>();

/** Full page and sidebar share one reactive draft; persisted keys remain account scoped. */
export function useQuestionDraft(sessionId:string,questions:ChatQuestion[]){
 const key='zhixu.question-batch.'+sessionId+'.'+questions.map(q=>q.id).join('.');
 const identity=userStorageKey(key);
 function restore():QuestionDraft{
  let raw:QuestionDraft={};try{raw=JSON.parse(userStorage.getItem(key)||'{}')||{};}catch{}
  return Object.fromEntries(questions.map(q=>{
   const value=raw[q.id];let ids=Array.isArray(value?.ids)?[...new Set(value.ids.filter(id=>typeof id==='string'&&q.options.some(o=>o.id===id)))]:[];
   if(q.type!=='multiple'||q.options.some(o=>ids.includes(o.id)&&(o.exclusive||o.kind==='undecided')))ids=ids.slice(0,1);
   return [q.id,{ids,custom:typeof value?.custom==='string'?value.custom.slice(0,2000):''}];
  }));
 }
 let entry=entries.get(identity);
 if(!entry){
  const value=ref<QuestionDraft>(restore()),scope=effectScope(true);
  scope.run(()=>watch(value,v=>{try{userStorage.setItem(key,JSON.stringify(v));}catch{}},{deep:true,flush:'sync'}));
  const storage=(event:StorageEvent)=>{if(event.key===identity){const next=restore();if(JSON.stringify(next)!==JSON.stringify(value.value))value.value=next;}};
  window.addEventListener('storage',storage);entry={value,users:0,scope,storage};entries.set(identity,entry);
 }
 entry.users++;const current=entry;
 onScopeDispose(()=>{if(--current.users===0){current.scope.stop();window.removeEventListener('storage',current.storage);entries.delete(identity);}});
 return current.value;
}

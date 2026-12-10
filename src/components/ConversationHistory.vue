<script setup lang="ts">
import {computed,nextTick,ref,useId} from 'vue';
import {History,Plus,Ellipsis,Trash2,X,Search,MessagesSquare} from 'lucide-vue-next';
import {addDays,beijingNow} from '../calendar';
import {useConversation} from '../composables/useConversations';
import type {HistoryItem} from '../composables/useConversationHistory';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';

const props=defineProps<{setId:string;waiting:boolean}>();
const emit=defineEmits<{new:[];switching:[]}>();
const c=useConversation(props.setId),{history,rootId,busy,pending}=c;
const {items,actions}=history;
const {sets}=useLearningWorkspace();
const setName=computed(()=>sets.value.find(set=>set.id===props.setId)?.name||'');
const trigger=ref<HTMLButtonElement|null>(null),panel=ref<HTMLDialogElement|null>(null),open=ref(false);
const panelId=useId(),menu=ref(''),readError=ref(''),reading=ref(false);
const search=ref(''),today=ref(beijingNow().day);
const clock=new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
const date=new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'numeric',day:'numeric'});
const groups=computed(()=>{
  const result=new Map<string,{item:HistoryItem;time:string}[]>();
  const query=search.value.trim().toLocaleLowerCase();
  for(const item of items.value){
    if(query&&![item.title,item.preview].some(value=>value.toLocaleLowerCase().includes(query)))continue;
    const stamp=new Date(item.last_exchange_at),valid=Number.isFinite(stamp.getTime());
    const day=valid?beijingNow(stamp).day:'';
    const label=day===today.value?'今天':day===addDays(today.value,-1)?'昨天':'更早';
    if(!result.has(label))result.set(label,[]);
    result.get(label)!.push({item,time:valid?(label==='更早'?date:clock).format(stamp):''});
  }
  return result;
});
async function refresh(){
  reading.value=true;readError.value='';
  try{await history.refresh();}catch(e){readError.value=(e as Error).message;}finally{reading.value=false;}
}
function show(){
  if(open.value||props.waiting)return;
  today.value=beijingNow().day;search.value='';open.value=true;
  panel.value?.showModal();
  void refresh();
}
function closed(){
  open.value=false;menu.value='';
  if(document.activeElement===document.body)trigger.value?.focus({preventScroll:true});
}
function close(){panel.value?.close();}
defineExpose({show});
async function choose(id:string){
  close();if(c.session.value?.id!==id){emit('switching');await c.select(id);}
}
function create(){close();emit('new');}
async function more(id:string){
  menu.value=menu.value===id?'':id;
  if(menu.value){await nextTick();panel.value?.querySelector<HTMLElement>('[role=menuitem]')?.focus({preventScroll:false});}
}
function remove(item:HistoryItem){
  menu.value='';void history.remove(item);
  void nextTick(()=>panel.value?.querySelector<HTMLElement>('.history-open,.history-empty button,.history-close')?.focus({preventScroll:true}));
}
function escape(e:KeyboardEvent){
  if(e.key!=='Escape')return;
  e.preventDefault();e.stopPropagation();
  if(menu.value){
    const id=menu.value;menu.value='';
    panel.value?.querySelector<HTMLElement>('[data-history-more="'+CSS.escape(id)+'"]')?.focus();
  }else close();
}
</script>
<template>
  <div class="conversation-toolbar history-toolbar">
    <button ref="trigger" type="button" class="history-trigger" aria-label="历史会话" aria-haspopup="dialog"
      :aria-expanded="open" :aria-controls="panelId" :data-session-id="rootId" :disabled="waiting" @click="show">
      <History :size="16"/><span>历史会话</span>
    </button>
    <button type="button" class="history-new" aria-label="新对话" :disabled="busy||waiting||!!pending" @click="create"><Plus :size="16"/>新对话</button>
    <slot/>
    <dialog :id="panelId" ref="panel" aria-label="历史会话列表" class="history-panel" @close="closed" @keydown="escape" @click.self="close">
      <div class="history-heading"><h2>{{ setName ? setName+' · ' : '' }}历史会话</h2><button class="history-close" aria-label="关闭历史会话" @click="close"><X :size="17"/></button></div>
      <label class="history-search"><Search :size="15"/><input v-model="search" type="search" aria-label="搜索会话" placeholder="搜索会话" autofocus></label>
      <div class="history-scroll">
        <p v-if="readError" class="history-error" role="alert">{{ readError }} <button @click="refresh">重新读取</button></p>
        <section v-for="[label,rows] of groups" :key="label" :aria-label="label" class="history-group">
          <h3>{{ label }}</h3>
          <div v-for="{item,time} in rows" :key="item.id" class="history-row" :class="{'history-current':rootId===item.id}">
            <button class="history-open" :data-open-session="item.id" :aria-current="rootId===item.id?'true':undefined"
              :aria-label="'打开会话：'+item.title" :disabled="busy" @click="choose(item.id)">
              <span class="history-row-icon"><MessagesSquare :size="16"/></span><span class="history-copy"><strong :title="item.title">{{ item.title }}</strong><small v-if="item.preview" :title="item.preview">{{ item.preview }}</small></span>
              <time :datetime="item.last_exchange_at" :title="item.last_exchange_at">{{ time }}</time><span v-if="item.pending_draft" class="history-draft">有未确认草案</span>
            </button>
            <button class="history-more" :data-history-more="item.id" :aria-label="'更多操作：'+item.title"
              aria-haspopup="menu" :aria-expanded="menu===item.id" @click="more(item.id)"><Ellipsis :size="18"/></button>
            <div v-if="menu===item.id" class="history-menu" role="menu"><button role="menuitem" @click="remove(item)"><Trash2 :size="15"/>删除会话</button></div>
          </div>
        </section>
        <div v-if="!groups.size&&!readError" class="history-empty">
          <p>{{ reading?'正在读取历史会话…':search?'没有匹配的会话':'还没有历史会话' }}</p>
          <button v-if="!reading" class="button secondary" :disabled="busy||!!pending" @click="create"><Plus :size="15"/>新建对话</button>
        </div>
      </div>
      <footer class="history-footer"><button class="button secondary" @click="close">返回对话</button></footer>
    </dialog>
    <Teleport :to="open&&panel?panel:'body'">
      <div v-if="actions.some(a=>a.phase!=='deleting')" class="history-notices" aria-label="会话操作结果" aria-live="polite">
        <div v-for="a in actions.filter(a=>a.phase!=='deleting')" :key="a.item.id" class="history-notice" :data-history-notice="a.item.id">
          <div><strong>{{ a.phase==='delete-error'?'删除失败':a.phase==='restore-error'?'撤销失败':'已删除会话' }}</strong>
            <span :title="a.item.title">{{ a.item.title }}</span>
            <small v-if="actions.some(other=>other.item.id!==a.item.id&&other.item.title===a.item.title)">第 {{ a.order }} 次删除<span v-if="a.item.preview"> · {{ a.item.preview }}</span></small>
            <small v-if="a.error">{{ a.error }}</small></div>
          <button v-if="a.phase==='delete-error'" @click="history.remove(a.item)">重试删除</button>
          <button v-else :disabled="a.phase==='restoring'" @click="history.restore(a)">{{ a.phase==='restoring'?'正在撤销…':a.phase==='restore-error'?'重试撤销':'撤销' }}</button>
        </div>
      </div>
    </Teleport>
  </div>
</template>
<style scoped>
.history-toolbar{justify-content:flex-start;gap:8px}
.history-trigger,.history-new,.history-close,.history-more,.history-menu button,.history-notice button{display:inline-flex;align-items:center;justify-content:center;gap:7px}
.history-trigger,.history-new{min-height:36px;padding:6px 11px;border:1px solid var(--border);border-radius:9px;background:var(--surface);color:var(--text);font-size:13px;white-space:nowrap}
.history-trigger:hover,.history-trigger[aria-expanded=true],.history-new:hover,.history-more:hover,.history-close:hover{background:var(--surface-raised)}
.history-panel{width:min(570px,calc(100vw - 24px));max-height:calc(100dvh - 24px);margin:auto;padding:0;overflow:auto;color:var(--text);background:var(--surface);border:1px solid var(--border);border-radius:12px;box-shadow:0 20px 56px #15241e2d}
.history-panel::backdrop{background:rgb(24 34 28 / .35)}
.history-search{display:flex;align-items:center;gap:7px;margin:12px 18px;color:var(--muted)}
.history-search input{width:min(320px,100%);border:1px solid var(--border);border-radius:7px;background:var(--surface);color:var(--text);padding:7px 9px}
.history-row-icon{display:grid;place-items:center;width:28px;height:28px;flex:none;border-radius:6px;background:var(--success-soft);color:var(--success)}
.history-draft{color:var(--warning);background:var(--warning-soft);font-size:11px;padding:3px 5px;border-radius:4px}
.history-footer{display:flex;justify-content:flex-end;border-top:1px solid var(--border);padding:10px 18px}
.history-heading{display:flex;align-items:center;justify-content:space-between;padding:10px 12px 8px 18px;border-bottom:1px solid var(--border)}
.history-heading h2{font-size:15px;font-weight:600;margin:0}.history-close,.history-more{width:36px;height:36px;flex-shrink:0;color:var(--muted);border-radius:8px}
.history-scroll{max-height:min(54vh,calc(100dvh - 175px));overflow-y:auto;overscroll-behavior:contain;padding:6px 8px 10px;scrollbar-width:thin}
.history-group h3{margin:10px 10px 4px;font-size:11px;line-height:1.6;font-weight:500;color:var(--muted)}
.history-row{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;padding-right:4px;margin:2px 0;border-radius:9px}
.history-current{background:var(--surface-raised)}.history-row:hover{background:var(--surface-raised)}
.history-open{display:flex;align-items:center;gap:9px;padding:10px 4px 10px 10px;text-align:left;min-width:0;min-height:44px;color:var(--text)}
.history-copy{display:grid;gap:4px;flex:1;min-width:0}.history-copy strong,.history-copy small,.history-notice span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.history-copy strong{font-size:13px;line-height:1.5;font-weight:550}.history-copy small,.history-open time{color:var(--muted);font-size:11px}.history-open time{white-space:nowrap;font-variant-numeric:tabular-nums}
.history-menu{grid-column:1/-1;justify-self:end;padding:0 0 6px}.history-menu button{border:1px solid var(--border);border-radius:8px;padding:8px 12px;background:var(--surface);font-size:13px;color:var(--text)}
.history-empty{display:grid;justify-items:center;gap:14px;padding:30px 12px;color:var(--muted);font-size:13px}.history-error{font-size:13px;padding:12px}
.history-notices{position:fixed;z-index:160;bottom:max(22px,env(safe-area-inset-bottom));left:50%;transform:translateX(-50%);display:grid;gap:8px;width:max-content;max-width:calc(100vw - 24px);pointer-events:none}
.history-notice{display:flex;align-items:center;gap:18px;padding:9px 12px 9px 16px;background:var(--text);color:var(--surface);border-radius:12px;box-shadow:0 4px 16px #211b1526;pointer-events:auto}
.history-notice>div{display:grid;min-width:0;gap:2px}.history-notice strong{font-size:13px}.history-notice span,.history-notice small{font-size:11px;max-width:28ch}.history-notice button{color:inherit;font-size:13px;text-decoration:underline;text-underline-offset:3px;min-height:36px;white-space:nowrap}
@media(max-width:767px){
  .history-toolbar{gap:3px}.history-trigger,.history-new{font-size:12px;padding:6px;gap:4px}
  .history-more,.history-close,.history-menu button{min-width:44px;min-height:44px}
  .history-draft{max-width:58px;line-height:1.2}
  .history-notices{bottom:max(12px,env(safe-area-inset-bottom));max-height:30dvh;overflow-y:auto}
}
</style>

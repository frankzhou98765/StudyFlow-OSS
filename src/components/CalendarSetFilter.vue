<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue';
import {Check,ChevronDown,Layers3} from 'lucide-vue-next';
import type {StudySet} from '../workspaceApi';
import HelpNote from './HelpNote.vue';
const props=defineProps<{sets:StudySet[];budget:number}>();
const selected=defineModel<string>({required:true}),paused=defineModel<boolean>('paused',{required:true});
const labels=computed(()=>{
  const names=new Map<string,number>();
  for(const set of props.sets)names.set(set.name,(names.get(set.name)||0)+1);
  return [{id:'',name:'全部学习集',date:''},...props.sets.map(set=>({
    id:set.id,name:set.name,date:(names.get(set.name)||0)>1?(set.created_at||'').slice(0,10):'',
  }))];
});
const nativePicker=CSS.supports('appearance','base-select')&&CSS.supports('selector(::picker(select))');
const wrap=ref<HTMLElement|null>(null),opened=ref(false),above=ref(false),cursor=ref(0);
const chosen=computed(()=>labels.value.find(option=>option.id===selected.value)||labels.value[0]);
function openList(){
  const box=wrap.value!.getBoundingClientRect();
  above.value=innerHeight-box.bottom<180&&box.top>innerHeight-box.bottom;
  cursor.value=Math.max(0,labels.value.indexOf(chosen.value));opened.value=true;
  reveal();
}
function reveal(){void nextTick(()=>wrap.value?.querySelector('[data-active="true"]')?.scrollIntoView({block:'nearest'}));}
function choose(id:string){selected.value=id;opened.value=false;}
function outside(event:PointerEvent){if(!wrap.value?.contains(event.target as Node))opened.value=false;}
watch(opened,value=>{if(value)document.addEventListener('pointerdown',outside);else document.removeEventListener('pointerdown',outside);});
onBeforeUnmount(()=>document.removeEventListener('pointerdown',outside));
let query='',lastKey=0;
function navigate(event:KeyboardEvent){
  if(event.key==='Tab'){opened.value=false;return;}
  if(event.key==='Escape'){if(opened.value){event.preventDefault();opened.value=false;}return;}
  if(['Enter',' '].includes(event.key)){
    event.preventDefault();if(opened.value)choose(labels.value[cursor.value]?.id||'');else openList();return;
  }
  const moving=['ArrowDown','ArrowUp','Home','End'].includes(event.key);
  if(!moving&&(event.key.length!==1||event.ctrlKey||event.metaKey||event.altKey))return;
  event.preventDefault();
  if(!opened.value)openList();
  if(moving){
    const last=labels.value.length-1;
    if(event.key==='Home')cursor.value=0;
    else if(event.key==='End')cursor.value=last;
    else cursor.value=Math.max(0,Math.min(last,cursor.value+(event.key==='ArrowDown'?1:-1)));
  }else{
    const now=performance.now();
    query=(now-lastKey<650?query:'')+event.key.toLocaleLowerCase();lastKey=now;
    const found=labels.value.findIndex(o=>o.name.toLocaleLowerCase().startsWith(query));
    if(found>=0)cursor.value=found;
  }
  reveal();
}
</script>
<template>
  <section class="calendar-set-filter">
    <div class="calendar-filter-heading"><label id="calendar-filter-label" for="calendar-set-filter">学习集筛选</label><HelpNote label="日历显示说明">
      <p>任务按学习计划中保存的日期显示。没有具体钟点的任务列在「待安排时间」。</p>
      <p>勾选暂停计划只改变显示范围，不会重新启用排期。</p><div class="calendar-help-budget">共享预算 <strong>{{ budget }} 分钟 / 天</strong></div>
    </HelpNote></div>
    <div ref="wrap" class="calendar-select-wrap"><Layers3 :size="15" aria-hidden="true"/>
      <select v-if="nativePicker" id="calendar-set-filter" v-model="selected">
        <option v-for="set in labels" :key="set.id" :value="set.id">{{ set.name }}{{ set.date?'　'+set.date+' 创建':'' }}</option>
      </select>
      <template v-else>
        <button id="calendar-set-filter" type="button" role="combobox" class="calendar-list-trigger" aria-haspopup="listbox" aria-labelledby="calendar-filter-label"
          :aria-expanded="opened" :aria-controls="opened?'calendar-set-options':undefined" :aria-activedescendant="opened?'calendar-option-'+cursor:undefined"
          @click="opened?opened=false:openList()" @keydown="navigate" @blur="opened=false">{{ chosen.name }}<ChevronDown :size="14"/></button>
        <ul v-if="opened" id="calendar-set-options" role="listbox" aria-labelledby="calendar-filter-label" class="calendar-set-options" :class="{'opens-above':above}">
          <li v-for="(set,i) in labels" :id="'calendar-option-'+i" :key="set.id" role="option" :aria-selected="selected===set.id" :data-active="i===cursor"
            @mousedown.prevent @click="choose(set.id)"><span>{{ set.name }}</span><small v-if="set.date">{{ set.date }} 创建</small><Check v-if="selected===set.id" :size="14"/></li>
        </ul>
      </template>
    </div>
    <label class="calendar-paused-filter"><input v-model="paused" type="checkbox">显示暂停排期的计划</label>
  </section>
</template>

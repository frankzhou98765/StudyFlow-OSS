<script setup lang="ts">
import {computed,onMounted,onUnmounted,ref,useId,watch} from 'vue';
import {Check,ChevronDown} from 'lucide-vue-next';
import {parseStudyMinutes} from '../taskReschedule';

const props=defineProps<{modelValue:number;disabled:boolean}>();
const emit=defineEmits<{'update:modelValue':[value:number];pending:[value:boolean]}>();
const root=ref<HTMLElement|null>(null),input=ref<HTMLInputElement|null>(null);
const text=ref(String(props.modelValue)),opened=ref(false),active=ref(-1),showError=ref(false),id=useId();
const parsed=computed(()=>parseStudyMinutes(text.value));
const pending=computed(()=>!props.disabled&&parsed.value!==props.modelValue);
const options=computed(()=>parsed.value!==null&&![15,30,60].includes(parsed.value)?[15,30,60,parsed.value]:[15,30,60]);
watch(pending,value=>emit('pending',value),{flush:'sync'});
watch(()=>props.modelValue,value=>{text.value=String(value);});
watch(()=>props.disabled,value=>{if(value)reset();});
function close(){opened.value=false;active.value=-1;}
function reset(){text.value=String(props.modelValue);showError.value=false;close();}
function dismiss(){if(!opened.value&&!pending.value&&!showError.value)return false;reset();return true;}
defineExpose({dismiss});
function open(){if(!props.disabled){opened.value=true;active.value=-1;}}
function commit(value=parsed.value){
  close();
  if(value===null){showError.value=true;return;}
  text.value=String(value);showError.value=false;
  if(value!==props.modelValue)emit('update:modelValue',value);
}
function leave(){if(props.disabled)return;if(pending.value)commit();else close();}
function outside(event:PointerEvent){if(!root.value?.contains(event.target as Node))leave();}
function focusout(event:FocusEvent){if(!root.value?.contains(event.relatedTarget as Node|null))leave();}
function keydown(event:KeyboardEvent){
  if(event.key==='ArrowDown'||event.key==='ArrowUp'){
    event.preventDefault();opened.value=true;
    active.value=active.value<0?(event.key==='ArrowDown'?0:options.value.length-1):(active.value+(event.key==='ArrowDown'?1:-1)+options.value.length)%options.value.length;
  }else if(event.key==='Enter'){
    event.preventDefault();commit(opened.value&&active.value>=0?options.value[active.value]:parsed.value);
  }else if(event.key==='Escape'){event.preventDefault();event.stopPropagation();reset();}
  else if(event.key==='Tab')leave();
}
onMounted(()=>document.addEventListener('pointerdown',outside));
onUnmounted(()=>{document.removeEventListener('pointerdown',outside);emit('pending',false);});
</script>
<template>
 <div ref="root" class="catchup-cap" :class="{open:opened,disabled}" @focusout="focusout">
  <div class="cap-control">
   <span aria-hidden="true">+</span>
   <input ref="input" v-model="text" type="text" role="combobox" inputmode="numeric" autocomplete="off" :disabled="disabled" aria-label="每天最多增加的学习时长" aria-autocomplete="list" :aria-expanded="opened" :aria-controls="id+'-list'" :aria-activedescendant="opened&&active>=0?id+'-'+active:undefined" :aria-invalid="showError||undefined" :aria-describedby="showError?id+'-error':opened?id+'-hint':undefined" @focus="input?.select();open()" @click="open" @input="showError=false;open()" @keydown="keydown">
   <span aria-hidden="true">分钟</span>
   <button type="button" class="cap-toggle" tabindex="-1" :disabled="disabled" aria-label="展开加时选项" :aria-expanded="opened" :aria-controls="id+'-list'" @mousedown.prevent @click="opened?close():(input?.focus(),open())"><ChevronDown :size="16"/></button>
  </div>
  <div v-if="opened" class="cap-popup">
   <div class="cap-caption">快捷选择</div>
   <div :id="id+'-list'" role="listbox" aria-label="加时快捷选项">
    <button v-for="(value,i) in options" :id="id+'-'+i" :key="value" type="button" role="option" tabindex="-1" class="cap-option" :class="{active:active===i,custom:i===3}" :aria-selected="value===modelValue" @pointerdown.prevent @click="commit(value)"><span>{{ i===3?'使用 ':'' }}+{{ value }} 分钟</span><small v-if="i===3">自定义</small><Check v-else :size="16"/></button>
   </div>
   <div :id="id+'-hint'" class="cap-hint">输入分钟数，回车确定</div>
  </div>
  <p v-if="showError" :id="id+'-error'" class="cap-error" role="alert">请输入 1–1440 之间的整数分钟</p>
 </div>
</template>
<style scoped>
.catchup-cap{position:relative;flex:none;width:132px;min-width:0;margin-left:auto}
.cap-control{height:36px;display:flex;align-items:center;gap:3px;border:1px solid var(--border);border-radius:7px;background:var(--surface);padding-left:8px}
.cap-control:focus-within,.open .cap-control{border-color:var(--success)}
.cap-control>span{font-size:12px;white-space:nowrap}.cap-control>span:first-child{color:var(--muted)}
.cap-control input{width:36px;min-width:0;height:auto;margin:0;border:0;background:transparent;color:var(--text);text-align:center;padding:4px 0;font:inherit;font-size:14px;font-variant-numeric:tabular-nums;border-radius:3px}
.cap-control input:focus-visible{outline:1px solid var(--success);outline-offset:1px}
.cap-toggle{display:grid;place-items:center;align-self:stretch;width:32px;padding:0;border:0;background:transparent;color:var(--muted);border-radius:0 7px 7px 0;margin-left:auto;cursor:pointer}
.cap-toggle svg{transition:transform 160ms}.open .cap-toggle svg{transform:rotate(180deg)}
.cap-popup{position:absolute;right:0;top:calc(100% + 6px);width:176px;z-index:4;background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:4px;box-shadow:0 6px 20px #182d201c}
.cap-caption{font-size:11px;color:var(--muted);padding:6px 8px 4px}
.cap-option{display:flex;align-items:center;justify-content:space-between;gap:6px;width:100%;min-height:32px;border:0;border-radius:5px;background:transparent;padding:6px 8px;color:var(--text);font:inherit;font-size:13px;font-variant-numeric:tabular-nums;text-align:left;cursor:pointer}
.cap-option:hover,.cap-option.active{background:color-mix(in srgb,var(--success) 5%,var(--surface))}
.cap-option[aria-selected=true]{background:color-mix(in srgb,var(--success) 10%,var(--surface));color:var(--success);font-weight:500}
.cap-option svg{visibility:hidden}.cap-option[aria-selected=true] svg{visibility:visible}
.cap-option small{font-size:11px;margin:0;color:var(--muted)}
.cap-option.custom{border-top:1px solid var(--border);border-radius:0 0 7px 7px;margin-top:4px}
.cap-hint{font-size:11px;line-height:1.5;color:var(--muted);padding:7px 8px 4px;border-top:1px solid var(--border);margin-top:4px}
.cap-error{position:absolute;right:0;top:calc(100% + 5px);width:200px;border:1px solid var(--border);border-radius:6px;padding:8px 10px;margin:0;color:var(--danger);background:var(--surface);z-index:4;font-size:12px;line-height:1.5}
.disabled{opacity:.45}.cap-control:has(input[aria-invalid=true]){border-color:var(--danger)}
@media(max-width:480px){.catchup-cap{margin-left:29px;margin-right:auto}.cap-popup,.cap-error{left:0;right:auto}}
@media(pointer:coarse){.catchup-cap{width:144px}.cap-control,.cap-option{min-height:44px}.cap-toggle{width:44px}.cap-control input{font-size:16px}}
@media(prefers-reduced-motion:reduce){.cap-toggle svg{transition:none}}
</style>

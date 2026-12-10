<script setup lang="ts">
import {computed,onMounted,ref,useId} from 'vue';
import {ArrowLeft} from 'lucide-vue-next';
import {parseStudyMinutes,studyDuration,type RescheduleTarget} from '../taskReschedule';

const props=defineProps<{targets:RescheduleTarget[];estimates:Record<string,number|''>}>();
const emit=defineEmits<{cancel:[];save:[estimates:Record<string,number|''> ]}>();
const form=ref<HTMLFormElement|null>(null),id=useId();
const original=props.targets.map(t=>props.estimates[t.taskId]||t.minutes||null);
const draft=ref(original.map(n=>n===null?'':String(n)));
const values=computed(()=>draft.value.map(parseStudyMinutes));
const valid=computed(()=>values.value.every(n=>n!==null));
const total=computed(()=>values.value.reduce<number>((sum,n)=>sum+(n||0),0));
const changed=computed(()=>values.value.filter((n,i)=>n!==original[i]).length);
const delta=computed(()=>total.value-original.reduce<number>((sum,n)=>sum+(n||0),0));
const deltaLabel=computed(()=>!changed.value?'按任务实际剩余量调整':'已调整 '+changed.value+' 项'+(!valid.value||original.includes(null)?'':delta.value===0?' · 总时长不变':' · 比原来'+(delta.value<0?'少 ':'多 ')+Math.abs(delta.value)+' 分钟'));
function save(){
  if(!valid.value)return;
  const estimates={...props.estimates};
  props.targets.forEach((t,i)=>{if(values.value[i]!==original[i])estimates[t.taskId]=values.value[i]!;});
  emit('save',estimates);
}
onMounted(()=>form.value?.querySelector<HTMLInputElement>('input')?.focus({preventScroll:true}));
</script>
<template>
 <form ref="form" class="catchup-duration-editor" @submit.prevent="save">
  <header><button type="button" class="text-link duration-back" @click="emit('cancel')"><ArrowLeft :size="16"/>返回补学预览</button><span>{{ targets.length }} 项任务</span></header>
  <div class="shift-body">
   <h2>调整补学时长</h2>
   <p class="duration-help">填写每项任务还需要的时间，已学部分不用重复计算</p>
   <div class="duration-columns"><span>所选任务</span><span>预计还需</span></div>
   <div v-for="(item,i) in targets" :key="item.taskId" class="duration-row" :class="{changed:values[i]!==original[i]}">
    <span class="duration-number">{{ String(i+1).padStart(2,'0') }}</span>
    <label :for="id+'-'+i">{{ item.title }}<small v-if="values[i]!==original[i]">{{ original[i]?'原预计 '+original[i]+' 分钟':'原时长待填写' }}</small></label>
    <div class="duration-input"><input :id="id+'-'+i" type="number" inputmode="numeric" min="1" max="1440" step="1" required :value="draft[i]" :aria-label="item.title+'预计还需分钟'" :aria-invalid="values[i]===null||undefined" :aria-describedby="values[i]===null?id+'-error':undefined" placeholder="待填写" @input="draft[i]=($event.target as HTMLInputElement).value" @focus="($event.target as HTMLInputElement).select()"><span>分钟</span></div>
   </div>
   <p v-if="!valid" :id="id+'-error'" class="duration-error" role="alert">请为每项任务填写 1–1440 之间的整数分钟</p>
  </div>
  <footer><small aria-live="polite"><strong>{{ valid?'共 '+studyDuration(total):'请检查预计还需时长' }}</strong><span :class="{'duration-delta':changed}">{{ deltaLabel }}</span></small><button type="button" class="button secondary" @click="emit('cancel')">取消修改</button><button type="submit" class="button primary" :disabled="!valid">完成，更新预览</button></footer>
 </form>
</template>
<style scoped>
.catchup-duration-editor{min-height:0;flex:1;display:flex;flex-direction:column;animation:duration-enter 200ms ease-out}
header,footer{display:flex;align-items:center;gap:9px;padding:12px 18px;flex:none}
header{justify-content:space-between;border-bottom:1px solid var(--border)}header>span{color:var(--muted);font-size:12px}
.duration-back{display:flex;align-items:center;gap:6px;min-height:36px;font-size:13px}
.duration-help{color:var(--muted);font-size:13px;line-height:1.7;margin:10px 0 18px}
.duration-columns{display:flex;justify-content:space-between;padding:10px 0;border-bottom:1px solid var(--border);font-size:12px;color:var(--muted)}
.duration-row{display:grid;grid-template-columns:24px minmax(0,1fr) 112px;gap:12px;align-items:center;min-height:60px;padding:10px 0;border-bottom:1px solid var(--border)}
.duration-number{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.duration-row label{min-width:0;overflow-wrap:anywhere;font-size:14px;font-weight:400;margin:0}
.duration-row small{display:block;color:var(--success);font-size:11px;margin-top:3px}
.duration-input{position:relative}.duration-input input{width:100%;height:40px;border:1px solid var(--border);border-radius:8px;background:var(--surface);color:var(--text);padding:8px 40px 8px 12px;font:inherit;font-size:16px;font-variant-numeric:tabular-nums;appearance:textfield}
.duration-input input::-webkit-inner-spin-button,.duration-input input::-webkit-outer-spin-button{appearance:none}
.duration-input>span{position:absolute;right:12px;top:10px;pointer-events:none;font-size:12px;color:var(--muted)}
.changed input{background:color-mix(in srgb,var(--success) 6%,var(--surface));border-color:var(--success)}
.duration-input input[aria-invalid=true]{border-color:var(--danger)}
.duration-error{font-size:12px;color:var(--danger);margin:12px 0}
footer{border-top:1px solid var(--border)}footer small{margin-right:auto;color:var(--muted)}footer small strong{font-size:16px!important;font-variant-numeric:tabular-nums}
.duration-delta{color:var(--success)}
@keyframes duration-enter{from{opacity:.35;transform:translateX(12px)}to{opacity:1;transform:translateX(0)}}
@media(max-width:480px){header,footer{padding:12px 16px}.duration-row{grid-template-columns:20px minmax(0,1fr) 100px;gap:8px;min-height:64px}.duration-row label{font-size:13px}.duration-input input{padding-left:8px}footer{flex-wrap:wrap}footer small{width:100%;flex-basis:100%}footer .primary{flex:1}}
@media(pointer:coarse){.duration-input input,.duration-back{min-height:44px}}
@media(prefers-reduced-motion:reduce){.catchup-duration-editor{animation:none}}
</style>

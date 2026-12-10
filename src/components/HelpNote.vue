<script setup lang="ts">
import {onBeforeUnmount,ref,useId} from 'vue';
import {CircleHelp,X} from 'lucide-vue-next';
defineProps<{label:string;title?:string}>();
const id=useId(),button=ref<HTMLButtonElement|null>(null),panel=ref<HTMLElement|null>(null),pos=ref({left:'0px',top:'0px'});
function place(){
  if(!panel.value?.matches(':popover-open')||!button.value)return;
  const a=button.value.getBoundingClientRect(),b=panel.value.getBoundingClientRect();
  const top=a.bottom+b.height+8<=innerHeight-10?a.bottom+8:a.top-b.height-8;
  pos.value={left:Math.max(10,Math.min(a.right-b.width,innerWidth-b.width-10))+'px',top:Math.max(10,top)+'px'};
}
function remove(){window.removeEventListener('resize',place);window.removeEventListener('scroll',place,true);}
function toggle(){
  remove();
  if(panel.value?.matches(':popover-open')){place();window.addEventListener('resize',place);window.addEventListener('scroll',place,true);}
}
onBeforeUnmount(remove);
</script>
<template>
  <button ref="button" type="button" class="disclosure-help" :aria-label="label" :title="label" :popovertarget="id"><CircleHelp :size="16" aria-hidden="true"/></button>
  <div :id="id" ref="panel" popover="auto" role="note" :aria-label="label" class="disclosure-help-note" :style="pos" @toggle="toggle">
    <header><strong>{{ title||label }}</strong><button type="button" :popovertarget="id" popovertargetaction="hide" :aria-label="'关闭'+label"><X :size="15"/></button></header><slot/>
  </div>
</template>

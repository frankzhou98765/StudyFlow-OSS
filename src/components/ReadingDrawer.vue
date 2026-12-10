<script setup lang="ts">
import {nextTick,onBeforeUnmount,onDeactivated,ref,useId,watch,type Component} from 'vue';
import {PanelRightOpen,X} from 'lucide-vue-next';
import {showSurface,dismissSurface} from '../disclosureMotion';
const props=defineProps<{title:string;icon?:Component;open?:boolean;label?:string;preview?:boolean;externalTrigger?:boolean;closeLabel?:string}>();
const emit=defineEmits<{opened:[];closed:[];'update:open':[value:boolean]}>();
const id=useId(),visible=ref(false),dialog=ref<HTMLDialogElement|null>(null),trigger=ref<HTMLButtonElement|null>(null);
let ticket=0,previous:HTMLElement|null=null;
async function show(){
  if(visible.value)return;
  const current=++ticket;
  previous=document.activeElement instanceof HTMLElement?document.activeElement:null;
  visible.value=true;emit('update:open',true);
  await nextTick();
  if(current!==ticket||!dialog.value)return;
  showSurface(dialog.value);emit('opened');
}
function finish(){
  if(!visible.value)return;
  ticket++;dialog.value?.close();visible.value=false;emit('update:open',false);emit('closed');
  if(previous?.isConnected&&previous!==document.body&&!previous.closest('[inert]'))previous.focus({preventScroll:true});
  else trigger.value?.focus({preventScroll:true});
  previous=null;
}
function close(){dismissSurface(dialog.value,finish);}
function outside(event:MouseEvent){
  if(event.target!==dialog.value||!dialog.value)return;
  const b=dialog.value.getBoundingClientRect();
  if(event.clientX<b.left||event.clientX>b.right||event.clientY<b.top||event.clientY>b.bottom)close();
}
watch(()=>props.open,value=>{if(value)void show();else if(value===false&&visible.value)close();},{immediate:true,flush:'post'});
onDeactivated(finish);
onBeforeUnmount(()=>{ticket++;dialog.value?.close();});
defineExpose({show,close});
</script>
<template>
  <div class="reading-entry">
    <button v-if="!externalTrigger" ref="trigger" type="button" class="disclosure-control reading-trigger" aria-haspopup="dialog" :aria-label="label" :aria-expanded="visible" :aria-controls="visible?id:undefined" @click="show">
      <component :is="icon||PanelRightOpen" :size="16" aria-hidden="true"/><slot name="trigger">{{ title }}</slot>
    </button>
    <div v-if="preview&&!visible" class="reading-preview"><slot :close="close"/></div>
    <dialog v-if="visible" :id="id" ref="dialog" class="reading-drawer" :aria-labelledby="id+'-title'" @cancel.prevent="close" @click="outside">
      <header class="reading-drawer-head"><component :is="icon||PanelRightOpen" :size="19" aria-hidden="true"/><h2 :id="id+'-title'">{{ title }}</h2><button type="button" class="icon-button" :aria-label="'关闭'+title" autofocus @click="close"><X :size="18"/></button></header>
      <div class="reading-drawer-body"><slot :close="close"/></div>
      <footer class="reading-drawer-foot"><slot name="actions" :close="close"/><button type="button" class="button secondary" @click="close">{{ closeLabel||'关闭' }}</button></footer>
    </dialog>
  </div>
</template>

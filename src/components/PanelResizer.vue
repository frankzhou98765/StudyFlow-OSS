<script setup lang="ts">
import {onUnmounted} from 'vue';
const props=defineProps<{side:'left'|'right';value:number;min:number;max:number;expandedMin:number;expandedFloor:number;controls:string;label:string}>();
const emit=defineEmits<{resize:[value:number];commit:[];cancel:[];dragging:[value:boolean]}>();
let pointer:number|null=null,startX=0,startValue=0,oldCursor='',oldSelection='';
let handle:HTMLElement|null=null;
const clamp=(value:number)=>Math.round(Math.max(props.min,Math.min(props.max,value)));
function move(event:PointerEvent){if(event.pointerId===pointer)emit('resize',clamp(startValue+(event.clientX-startX)*(props.side==='left'?1:-1)));}
function stop(commit:boolean){
  if(pointer===null)return;
  const id=pointer;pointer=null;
  if(handle?.hasPointerCapture(id))handle.releasePointerCapture(id);
  handle=null;window.removeEventListener('pointermove',move);window.removeEventListener('pointerup',up);window.removeEventListener('pointercancel',cancel);window.removeEventListener('keydown',escape);window.removeEventListener('blur',cancel);window.removeEventListener('resize',cancel);
  document.body.style.cursor=oldCursor;document.body.style.userSelect=oldSelection;
  if(commit)emit('commit');else emit('cancel');
  emit('dragging',false);
}
function up(event:PointerEvent){if(event.pointerId===pointer)stop(true);}
function cancel(){stop(false);}
function escape(event:KeyboardEvent){if(event.key==='Escape'){event.preventDefault();stop(false);}}
function down(event:PointerEvent){
  if(event.button!==0||pointer!==null)return;event.preventDefault();(event.currentTarget as HTMLElement).focus();
  pointer=event.pointerId;startX=event.clientX;startValue=document.getElementById(props.controls)?.getBoundingClientRect().width??props.value;
  handle=event.currentTarget as HTMLElement;
  if(event.isTrusted)handle.setPointerCapture(event.pointerId);
  oldCursor=document.body.style.cursor;oldSelection=document.body.style.userSelect;
  document.body.style.cursor='col-resize';document.body.style.userSelect='none';emit('dragging',true);
  emit('resize',clamp(startValue));
  window.addEventListener('pointermove',move);window.addEventListener('pointerup',up);window.addEventListener('pointercancel',cancel);window.addEventListener('keydown',escape);window.addEventListener('blur',cancel);window.addEventListener('resize',cancel);
}
function key(event:KeyboardEvent){
  if(pointer!==null)return;
  let value=props.value;
  if(event.key==='Home')value=props.min;
  else if(event.key==='End')value=props.max;
  else if(['ArrowLeft','ArrowRight'].includes(event.key)){
    const direction=(event.key==='ArrowRight'?1:-1)*(props.side==='left'?1:-1);
    value=direction>0&&value<=props.min?props.expandedMin:value+direction*(event.shiftKey?50:10);
    if(direction<0&&value<props.expandedFloor)value=props.min;
  }
  else return;
  event.preventDefault();emit('resize',clamp(value));emit('commit');
}
onUnmounted(()=>stop(false));
</script>
<template><div class="panel-resizer" role="separator" tabindex="0" aria-orientation="vertical" :aria-label="label" :aria-controls="controls" :aria-valuenow="Math.round(value)" :aria-valuemin="min" :aria-valuemax="Math.round(max)" :title="`${label}：拖动或使用左右方向键，Home / End 调到边界`" @pointerdown="down" @keydown="key"/></template>

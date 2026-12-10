<script setup lang="ts">
import {reducedMotion} from '../disclosureMotion';
const props=defineProps<{disabled?:boolean}>();
const active=new WeakMap<HTMLElement,Animation>();
function animate(node:Element, done:()=>void, opening:boolean) {
  const el=node as HTMLElement;
  const previous=active.get(el);
  const from=previous?el.getBoundingClientRect().height:opening?0:el.getBoundingClientRect().height;
  previous?.cancel();
  if(props.disabled||reducedMotion()||!el.animate){
    active.delete(el);delete el.dataset.foldState;done();return;
  }
  const to=opening?el.getBoundingClientRect().height:0;
  el.dataset.foldState=opening?'opening':'closing';
  const motion=el.animate([{height:from+'px'},{height:to+'px'}],
    {duration:opening?160:120,easing:'cubic-bezier(.2,0,.2,1)',fill:'both'});
  active.set(el,motion);
  motion.onfinish=()=>{
    if(active.get(el)!==motion)return;
    active.delete(el);delete el.dataset.foldState;done();motion.cancel();
  };
}
function enter(el:Element,done:()=>void){animate(el,done,true);}
function leave(el:Element,done:()=>void){animate(el,done,false);}
</script>
<template><Transition :css="false" @enter="enter" @leave="leave"><slot/></Transition></template>

<script setup lang="ts">
import {surfaceIntent} from '../actionControls';
import {reducedMotion} from '../disclosureMotion';

const running = new WeakMap<Element, Animation[]>();
function cancel(el: Element) {
  for (const motion of running.get(el) || []) motion.cancel();
  running.delete(el);
  (el as HTMLElement).inert = false;
  el.removeAttribute('aria-hidden');
}
function move(el: Element, done: () => void, enter: boolean) {
  cancel(el);
  const panel = el.querySelector<HTMLElement>('[role="dialog"]');
  const intent = surfaceIntent();
  if (!panel || reducedMotion() || !el.animate || (enter ? intent !== 'open' : intent !== 'close')) {
    done(); return;
  }
  (el as HTMLElement).inert = !enter;
  if(!enter) el.setAttribute('aria-hidden','true');
  const frames = enter ? [0, 1] : [1, 0];
  const timing = {duration: enter ? 140 : 100, easing: 'cubic-bezier(.2,0,.2,1)', fill: 'both' as const};
  const shade = el.animate(frames.map(opacity => ({opacity})), timing);
  const sheet = panel.animate(frames.map(v => ({transform: 'translateY('+((1-v)*6)+'px)'})), timing);
  running.set(el, [shade, sheet]);
  shade.onfinish = () => { done(); cancel(el); };
}
</script>
<template>
  <Transition appear :css="false" @enter="(el,done)=>move(el,done,true)" @leave="(el,done)=>move(el,done,false)" @enter-cancelled="cancel" @leave-cancelled="cancel"><slot/></Transition>
</template>

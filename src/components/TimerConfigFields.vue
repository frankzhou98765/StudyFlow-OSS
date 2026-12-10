<script setup lang="ts">
import { Check } from 'lucide-vue-next';
import { timerColors, type TimerConfig } from '../focus';
const props=defineProps<{config:TimerConfig}>();
const emit=defineEmits<{change:[config:TimerConfig]}>();
function change(patch:Partial<TimerConfig>){emit('change',{...props.config,...patch});}
function minutes(event:Event,key:'focus_minutes'|'break_minutes'){
  const input=event.target as HTMLInputElement;
  if(!input.reportValidity()){input.value=String(props.config[key]);return;}
  change({[key]:input.valueAsNumber});
}
</script>
<template>
  <fieldset><legend>模式</legend><div class="timer-modes">
    <button type="button" :aria-pressed="config.mode==='timer'" @click="change({mode:'timer'})">计时器</button>
    <button type="button" :aria-pressed="config.mode==='pomodoro'" @click="change({mode:'pomodoro'})">番茄钟</button>
  </div></fieldset>
  <div class="timer-lengths">
    <label>{{ config.mode==='timer'?'时长':'专注时长' }}<span><input aria-label="专注时长（分钟）" type="number" min="1" max="120" required :value="config.focus_minutes" @change="minutes($event,'focus_minutes')"><small>分钟</small></span></label>
    <label v-if="config.mode==='pomodoro'">休息时长<span><input aria-label="休息时长（分钟）" type="number" min="1" max="30" required :value="config.break_minutes" @change="minutes($event,'break_minutes')"><small>分钟</small></span></label>
  </div>
  <fieldset><legend>面板颜色</legend><div class="timer-swatches">
    <button v-for="([name,hex],key) in timerColors" :key="key" type="button" :aria-label="name" :title="name" :aria-pressed="config.color===key" :style="{backgroundColor:hex,color:key==='charcoal'?'white':'#193c31'}" @click="change({color:key})"><Check v-if="config.color===key" :size="15"/></button>
  </div></fieldset>
</template>

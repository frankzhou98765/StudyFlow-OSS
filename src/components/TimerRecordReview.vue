<script setup lang="ts">
import { computed } from 'vue';
import { Check, Clock3, Layers2, RefreshCw } from 'lucide-vue-next';
import { useTaskFocus } from '../composables/useTaskFocus';
import { focusDuration, focusIntervals } from '../focus';
import { subjectTone } from '../focusStatistics';
defineEmits<{discard:[]}>();
const f=useTaskFocus();
const {session,reviewSeconds,review,added,busy,contextLoading,contextError,task,displayTitle}=f;
const spans=computed(()=>session.value?focusIntervals(session.value):[]);
const pause=computed(()=>spans.value.reduce((sum,s)=>sum+s.pause,0));
const total=computed(()=>focusDuration(reviewSeconds.value).split(' '));
const canSave=computed(()=>session.value?.status==='review'&&!busy.value&&!contextLoading.value&&!contextError.value&&!!f.context.value);
</script>
<template>
  <form v-if="session" class="timer-review" @submit.prevent="f.confirm">
    <div class="timer-review-scope"><Layers2 :size="16"/>{{ session.set_name }} / <span :class="subjectTone(session.module_index||0)"><i class="timer-dot"/>{{ session.module_name||'未归属' }}</span><small>{{ session.mode==='timer'?'计时器':'番茄钟' }}</small></div>
    <div class="timer-review-total"><b>{{ total[0] }}</b><strong>{{ total.slice(1).join(' ') }}</strong><span>实际专注 · {{ reviewSeconds>0?1:0 }} 轮</span></div>
    <div v-if="spans.length" class="timer-date"><Clock3 :size="13"/>{{ spans[0].date }} · 北京时间</div>
    <section class="timer-intervals">
      <header><strong>实际专注时段</strong><span v-if="pause">中途暂停 {{ focusDuration(pause) }}</span></header>
      <div v-if="spans.length" class="timer-strip" aria-label="专注与暂停的实际比例"><template v-for="(s,i) in spans" :key="i"><i v-if="s.pause" class="timer-gap" :style="{flexGrow:s.pause}"/><i :style="{flexGrow:s.seconds}"/></template></div>
      <div v-for="(s,i) in spans" :key="i" class="timer-interval"><span :class="subjectTone(session.module_index||0)"><i class="timer-dot"/>{{ s.label }}</span><small>{{ focusDuration(s.seconds) }}</small></div>
      <p v-if="!spans.length" class="timer-note">{{ session.status==='review'?'暂无可核对的起止时段':'正在同步实际时段…' }}</p>
    </section>
    <p v-if="contextError" class="workspace-error" role="alert">{{ contextError }}</p>
    <template v-if="session.task_id">
      <strong class="focus-task-title">{{ displayTitle }}</strong>
      <button type="button" class="timer-link" :disabled="busy||contextLoading" @click="f.readTask()"><RefreshCw :size="13"/>重新读取任务累计用时</button>
      <fieldset class="timer-task-review" :disabled="busy||contextLoading||!!contextError||!task">
        <label>完成情况<select v-model="review.status"><option value="pending">尚未完成</option><option value="partial">部分完成</option><option value="done">已完成</option></select></label>
        <label>本项任务累计用时（分钟）<input v-model.number="review.actual_minutes" type="number" min="0" required></label>
        <button type="button" class="timer-link" :disabled="added||reviewSeconds<60" @click="f.addMinutes">{{ added?'已加上本次计时':`加上本次 ${Math.floor(reviewSeconds/60)} 分钟` }}</button>
        <label>收获或遇到的困难<textarea v-model="review.note" rows="2" maxlength="1000" placeholder="记下这次学习的收获…"></textarea></label>
      </fieldset>
    </template>
    <button v-else-if="contextError" type="button" class="timer-link" @click="f.readTask()">重新读取科目归属</button>
    <div class="timer-review-actions"><button class="timer-primary" :disabled="!canSave"><Check :size="17"/>{{ busy?'正在保存…':session.task_id?'确认保存学习记录':'确认保存本轮' }}</button>
      <button type="button" class="timer-link" :disabled="busy" @click="$emit('discard')">放弃本轮</button></div>
  </form>
</template>

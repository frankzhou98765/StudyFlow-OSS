<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue';
import { CalendarClock, Info, Layers, X } from 'lucide-vue-next';
import PublicHeader from '../components/PublicHeader.vue';
import LandingStudyDemo from '../components/LandingStudyDemo.vue';
import { landingExamples } from '../landingExamples';

const props = defineProps<{ ready: boolean; busy: boolean; guestEnabled: boolean; registration: boolean; error: string; connectionError: string }>();
const emit = defineEmits<{ start: [goal: string]; retry: [] }>();
const selected = ref(0), adjustmentOpen = ref(false), goal = ref('');
const example = computed(() => landingExamples[selected.value]!);
const demo = ref<InstanceType<typeof LandingStudyDemo> | null>(null);
const dialog = ref<HTMLDialogElement | null>(null), input = ref<HTMLTextAreaElement | null>(null);
const announcement = ref('');
const submitLabel = computed(() => {
  if (props.busy) return '正在打开学习空间…';
  if (!props.ready && !props.connectionError) return '正在连接…';
  if (props.guestEnabled) return '带入规划对话';
  return props.registration ? '创建账号并规划' : '登录并规划';
});

function choose(index: number) {
  selected.value = index;
  adjustmentOpen.value = false;
  demo.value?.reset();
  demo.value?.reveal(true);
  announcement.value = '已切换至' + example.value.title + '，每天 ' + example.value.minutes + ' 分钟。';
}
function openGoal() {
  if (!dialog.value || dialog.value.open) return;
  demo.value?.pause();
  dialog.value.showModal();
  input.value?.focus();
}
function closeGoal() { if (!props.busy) dialog.value?.close(); }
function backdrop(event: MouseEvent) {
  if (event.target !== dialog.value || !dialog.value) return;
  const box = dialog.value.getBoundingClientRect();
  if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) closeGoal();
}
function fillExample() {
  goal.value = example.value.goal;
  input.value?.focus();
}
function start(withGoal: boolean) {
  if (!props.ready || props.busy || props.connectionError) return;
  const text = goal.value.trim();
  if (withGoal ? !text : !props.guestEnabled) return;
  emit('start', withGoal ? text : '');
}
function followHash() { if (location.hash === '#start') openGoal(); }
onMounted(() => { nextTick(followHash); window.addEventListener('hashchange', followHash); });
onUnmounted(() => window.removeEventListener('hashchange', followHash));
</script>

<template>
  <div class="landing-page">
    <a class="lp-skip" href="#main">跳至主要内容</a>
    <PublicHeader/>
    <main id="main" class="lp-main" tabindex="-1">
      <section class="lp-wrap lp-hero" aria-labelledby="landing-title">
        <div class="lp-intro">
          <p class="lp-category"><span class="lp-short-rule"/>AI 学习规划</p>
          <h1 id="landing-title"><span>从一个目标，</span><span>到今天这一步。</span></h1>
          <p class="lp-description">告诉知序你想学什么、每天有多少时间。<br class="lp-desktop-break">一起定下阶段路线，把第一天要做的事排出来。</p>
          <div class="lp-actions">
            <button id="start" class="lp-action lp-primary lp-plan" @click="openGoal">规划我的学习</button>
            <button class="lp-action lp-secondary lp-hero-play" @click="demo?.playFromHero()">{{ demo?.heroLabel ?? '看 18 秒演示' }}</button>
          </div>
        </div>
        <LandingStudyDemo ref="demo" :example="example"/>
      </section>
      <section id="examples" class="lp-scenarios" aria-labelledby="lp-example-heading">
        <div class="lp-wrap">
          <div class="lp-section-head"><h2 id="lp-example-heading">换个目标，看看第一天。</h2><span>选择场景可切换上方示例</span></div>
          <div class="lp-catalog" role="group" aria-label="学习场景">
            <button v-for="(item,i) in landingExamples" :key="item.id" :class="['lp-course-option','lp-'+item.id]" :aria-pressed="selected===i" @click="choose(i)">
              <span class="lp-notebook" aria-hidden="true"><b>{{ item.mark }}</b></span>
              <span class="lp-course-summary"><strong>{{ item.label }}</strong><small>{{ item.title }} · {{ item.duration }}</small></span>
              <span class="lp-choice-mark" aria-hidden="true"/>
            </button>
          </div>
        </div>
      </section>
      <section class="lp-adjust lp-wrap" aria-labelledby="lp-adjust-title">
        <div class="lp-adjust-copy"><p class="lp-category"><span class="lp-short-rule"/>计划调整</p><h2 id="lp-adjust-title">这周很忙，<br>还能怎么学？</h2><p>告诉知序你有多少时间。先看剩余任务怎么调，确认后再更新计划。</p></div>
        <div class="lp-adjust-example">
          <header><span><CalendarClock aria-hidden="true"/>{{ example.title }}</span><small>调整示例</small></header>
          <div class="lp-adj-content">
            <p>这周每天只有 {{ example.adjustedMinutes }} 分钟了。</p>
            <div class="lp-adjust-values"><div><small>原每日投入</small><strong>{{ example.minutes }} <em>分钟</em></strong></div><div><small>调整后投入</small><strong>{{ example.adjustedMinutes }} <em>分钟</em></strong></div></div>
            <button class="lp-text-btn" :aria-expanded="adjustmentOpen" aria-controls="lp-adjust-detail" @click="adjustmentOpen = !adjustmentOpen">{{ adjustmentOpen ? '收起调整示例' : '展开调整示例' }}</button>
            <div v-show="adjustmentOpen" id="lp-adjust-detail"><p>{{ example.adjustment }}</p></div>
          </div>
        </div>
      </section>
    </main>
    <footer class="lp-site-footer"><div class="lp-wrap"><span>知序 · StudyFlow</span><a href="#main">返回顶部</a></div></footer>

    <dialog ref="dialog" class="lp-goal-dialog" aria-labelledby="lp-dialog-title" @click="backdrop" @cancel="busy && $event.preventDefault()">
      <div class="lp-dialog-top"><span class="lp-dialog-mark"><Layers aria-hidden="true"/></span><button class="lp-icon-button" aria-label="关闭" :disabled="busy" @click="closeGoal"><X aria-hidden="true"/></button></div>
      <h2 id="lp-dialog-title">你想学什么？</h2><p>说说你的目标、基础和每天能用的时间。</p>
      <form aria-label="开始学习体验" :aria-busy="busy" @submit.prevent="start(true)">
        <label for="public-goal">学习目标</label>
        <textarea id="public-goal" ref="input" v-model="goal" name="learning-goal" maxlength="600" rows="3" required :disabled="busy" placeholder="例如：我想用 8 周入门 Python，每天可以学 45 分钟。"/>
        <div class="lp-input-helper"><button type="button" class="lp-text-btn" :disabled="busy" @click="fillExample">使用当前示例</button><span>{{ goal.length }} / 600</span></div>
        <div class="lp-dialog-foot">
          <button type="submit" class="lp-action lp-primary" :disabled="!ready || busy || !!connectionError || !goal.trim()">{{ submitLabel }}</button>
          <button v-if="guestEnabled" type="button" class="lp-text-btn" :disabled="busy || !ready || !!connectionError" @click="start(false)">体验游客空间</button>
        </div>
        <p v-if="connectionError || error" role="alert" class="lp-error">{{ connectionError || error }}
          <button v-if="connectionError" type="button" class="lp-text-btn" @click="emit('retry')">重新连接</button>
        </p>
      </form>
      <div class="lp-entry-note"><Info aria-hidden="true"/>{{ guestEnabled ? '游客使用演示 AI。学习目标会带入对话，可编辑后再发送。' : '学习目标会带入对话，可编辑后再发送。' }}</div>
    </dialog>
    <div class="sr-only" role="status">{{ announcement }}</div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ArrowLeftRight, Check, ExternalLink, Plus, Presentation, Search } from 'lucide-vue-next';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import type { StudySet } from '../workspaceApi';

const props = defineProps<{ collapsed: boolean; mobile: boolean }>();
const emit = defineEmits<{ navigated: [] }>();
const { sets, activeSet, setId, switchSet } = useLearningWorkspace();
const route = useRoute();
const trigger = ref<HTMLButtonElement | null>(null), panel = ref<HTMLElement | null>(null);
const input = ref<HTMLInputElement | null>(null), results = ref<HTMLElement | null>(null);
const open = ref(false), query = ref('');
const position = ref({ left: '12px', top: '12px' });
const availableSets = computed(() => sets.value.filter(item => !item.archived));
const currentSet = computed(() => activeSet.value?.archived ? null : activeSet.value);
const matchingSets = computed(() => {
  const text = query.value.trim().toLocaleLowerCase();
  return availableSets.value.filter(item => !text || (item.name + ' ' + item.subject).toLocaleLowerCase().includes(text));
});
const visibleSets = computed(() => matchingSets.value.slice(0, 50));

function placePanel() {
  if (!open.value || !trigger.value || !panel.value) return;
  const anchor = trigger.value.getBoundingClientRect(), box = panel.value.getBoundingClientRect();
  const preferredLeft = props.collapsed ? anchor.right + 10 : anchor.left;
  let top = anchor.bottom + 8;
  if (top + box.height > innerHeight - 12) top = anchor.top - box.height - 8;
  position.value = {
    left: Math.max(12, Math.min(preferredLeft, innerWidth - box.width - 12)) + 'px',
    top: Math.max(12, Math.min(top, innerHeight - box.height - 12)) + 'px',
  };
}
async function toggle() {
  if (open.value) { close(true); return; }
  query.value = '';
  panel.value?.showPopover(); open.value = true;
  await nextTick(); placePanel(); input.value?.focus();
}
function close(restoreFocus = false) {
  panel.value?.hidePopover(); open.value = false;
  if (restoreFocus) trigger.value?.focus();
}
function onToggle() {
  open.value = panel.value?.matches(':popover-open') || false;
  if (!open.value) query.value = '';
}
function navigateAway() { close(); emit('navigated'); }
async function select(item: StudySet) {
  close(); emit('navigated');
  if (setId.value !== item.id) await switchSet(item.id);
}
function focusResult(index: number) {
  const buttons = results.value?.querySelectorAll<HTMLButtonElement>('button');
  if (buttons?.length) buttons[Math.max(0, Math.min(index, buttons.length - 1))]?.focus();
}
function moveResult(event: KeyboardEvent) {
  const buttons = Array.from(results.value?.querySelectorAll<HTMLButtonElement>('button') || []);
  const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
  if (event.key === 'ArrowDown') { event.preventDefault(); focusResult(index + 1); }
  else if (event.key === 'ArrowUp') { event.preventDefault(); if (index <= 0) input.value?.focus(); else focusResult(index - 1); }
  else if (event.key === 'Home') { event.preventDefault(); focusResult(0); }
  else if (event.key === 'End') { event.preventDefault(); focusResult(buttons.length - 1); }
}
function lastVisit(value: string | null) {
  if (!value) return '尚未访问';
  const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(value)) / 60000));
  if (minutes < 1) return '刚刚访问';
  if (minutes < 60) return minutes + ' 分钟前访问';
  if (minutes < 1440) return Math.floor(minutes / 60) + ' 小时前访问';
  return '最近访问 ' + new Date(value).toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric' });
}

watch(() => route.fullPath, () => close());
watch(() => [props.collapsed, props.mobile], () => close());
watch([query, visibleSets], async () => { await nextTick(); placePanel(); });
onMounted(() => { window.addEventListener('resize', placePanel); window.addEventListener('scroll', placePanel, true); });
onUnmounted(() => { close(); window.removeEventListener('resize', placePanel); window.removeEventListener('scroll', placePanel, true); });
</script>

<template>
  <div :class="['study-set-switcher', { compact: collapsed }]">
    <button ref="trigger" type="button" class="study-set-trigger" data-set-switcher-trigger aria-label="切换学习集" :title="currentSet?.name || '选择学习集'" aria-haspopup="dialog" aria-controls="study-set-picker" :aria-expanded="open" @click="toggle">
      <span class="study-set-thumbnail" aria-hidden="true"><Presentation :size="18" :stroke-width="1.5" /></span>
      <span class="study-set-trigger-name" :aria-hidden="collapsed">{{ currentSet?.name || '选择学习集' }}</span>
      <span class="study-set-trigger-arrow" aria-hidden="true"><ArrowLeftRight :size="14" /></span>
    </button>
    <div id="study-set-picker" ref="panel" popover="auto" role="dialog" aria-label="选择学习集" class="study-set-popover" :style="position" @toggle="onToggle" @keydown.esc.stop.prevent="close(true)">
      <label class="study-set-picker-search"><Search :size="14" aria-hidden="true" /><input ref="input" v-model="query" type="search" aria-label="搜索学习集以切换" placeholder="搜索学习集…" autocomplete="off" @keydown.down.prevent="focusResult(0)"></label>
      <ul v-if="visibleSets.length" ref="results" class="study-set-picker-results" aria-label="可切换的学习集" @keydown="moveResult">
        <li v-for="item in visibleSets" :key="item.id"><button type="button" :data-study-set-id="item.id" :aria-label="'切换到学习集：' + item.name" :aria-current="currentSet?.id === item.id ? 'true' : undefined" @click="select(item)">
          <span class="study-set-thumbnail small" aria-hidden="true"><Presentation :size="16" :stroke-width="1.5" /></span>
          <span class="study-set-result-copy"><strong :title="item.name">{{ item.name }}</strong><small>{{ lastVisit(item.last_visited_at) }}</small></span>
          <Check v-if="currentSet?.id === item.id" :size="14" class="study-set-selected" aria-hidden="true" />
        </button></li>
      </ul>
      <p v-else class="study-set-picker-empty" role="status">{{ query.trim() ? '没有找到相关学习集' : '还没有可切换的学习集' }}</p>
      <p v-if="matchingSets.length > 50" class="study-set-picker-limit">显示前 50 个，搜索可查找其他学习集。</p>
      <div class="study-set-picker-actions"><RouterLink to="/sets" @click="navigateAway"><ExternalLink :size="14" />查看全部学习集</RouterLink><RouterLink to="/sets?create=1" @click="navigateAway"><Plus :size="15" />创建学习集</RouterLink></div>
    </div>
  </div>
</template>

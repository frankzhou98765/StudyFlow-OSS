<script setup lang="ts">
import ReadingDrawer from './ReadingDrawer.vue';
import type {Component} from 'vue';
defineProps<{title:string;mobile:boolean;open:boolean;icon?:Component}>();
const emit=defineEmits<{close:[]}>();
</script>
<template>
  <component :is="mobile?ReadingDrawer:'section'" v-if="!mobile||open" class="note-tool-panel"
    v-bind="mobile?{title,icon,open:true,externalTrigger:true}:{}" @closed="emit('close')">
    <h2 v-if="!mobile">{{title}}<component v-if="icon" :is="icon" :size="16" aria-hidden="true"/></h2>
    <slot/>
  </component>
</template>
<style scoped>
section.note-tool-panel{min-width:0;padding:19px 21px 14px;background:var(--surface);border:1px solid var(--border);border-radius:12px}
h2{display:flex;align-items:center;justify-content:space-between;font-size:17px;margin:0 0 9px;line-height:1.45}h2 svg{color:var(--muted)}
@media(max-width:700px){
 .note-tool-panel :deep(.reading-drawer){inset:auto 0 0;width:100%;height:auto;max-height:86dvh;max-width:none;border-radius:16px 16px 0 0;--drawer-away:translateY(100%)}
 .note-tool-panel :deep(.reading-drawer)::before{content:"";margin:8px auto 0;display:block;flex:none;width:38px;height:3px;border-radius:3px;background:var(--border-strong,var(--border))}
 .note-tool-panel :deep(.reading-drawer-head){padding:13px 16px 10px}.note-tool-panel :deep(.reading-drawer-body){padding:6px 16px 14px}.note-tool-panel :deep(.reading-drawer-foot){padding:9px 16px}
}
</style>

<script setup lang="ts">
import {computed} from 'vue';
import {ChevronRight} from 'lucide-vue-next';
import type {ResearchSource} from '../workspaceApi';
import type {NoteSource} from '../noteTypes';
import {position,sourceKind} from '../noteSources';
const props=defineProps<{link:NoteSource;source?:ResearchSource;row?:boolean;compact?:boolean}>();
const kind=computed(()=>sourceKind(props.source));
</script>
<template><button type="button" class="note-source-control" :class="{row,compact}" aria-haspopup="dialog" :aria-label="(source?.title||kind.label)+' · '+position(link,source)" >
  <component :is="kind.icon" :size="compact?13:16" aria-hidden="true"/><span v-if="!compact">{{row?(source?.title||kind.label):kind.label}}</span><b>{{position(link,source)}}</b><ChevronRight v-if="row" :size="14" aria-hidden="true"/>
</button></template>
<style scoped>
.note-source-control{display:inline-flex;align-items:center;gap:7px;min-height:42px;border:1px solid transparent;border-radius:8px;background:var(--success-soft);color:var(--success);padding:5px 10px;font:inherit;font-size:13px;cursor:pointer;text-align:left;transition:background-color .15s,border-color .15s}.note-source-control:hover,.note-source-control:focus-visible{border-color:var(--success)}.note-source-control:focus-visible{outline:2px solid var(--accent-ink);outline-offset:2px}.note-source-control b{font-size:12px;font-variant-numeric:tabular-nums;white-space:nowrap;border-left:1px solid var(--border);padding-left:7px}.row{width:100%;background:var(--surface);color:var(--text);border-color:var(--border);min-height:48px}.row span{flex:1}.row svg{flex:none;color:var(--success)}.row b{color:var(--muted);border:0}@media(max-width:700px){.note-source-control{min-height:44px}}@media(prefers-reduced-motion:reduce){.note-source-control{transition:none}}
</style>
<style scoped>
.compact{min-height:27px;padding:2px 6px;gap:4px;margin-inline-start:3px;vertical-align:middle;border:1px solid var(--border);border-radius:5px}.compact b{padding:0;border:0;font-size:11px}
@media(max-width:700px){.compact{min-height:30px}}
</style>

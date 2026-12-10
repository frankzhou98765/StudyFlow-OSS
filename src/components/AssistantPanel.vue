<script setup lang="ts">
import { Sparkles, PanelRightClose } from 'lucide-vue-next';
import ConversationPane from './ConversationPane.vue';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
const emit=defineEmits<{close:[];action:[]}>();
const id=useLearningWorkspace().setId.value;
</script>
<template><header class="assistant-panel-header"><span class="assistant-mark"><Sparkles :size="17"/></span><strong>知序 AI</strong><button class="icon-button" aria-label="收起 AI 助手" @click="emit('close')"><PanelRightClose :size="18"/></button></header><ConversationPane :scope-set-id="id" compact/></template>

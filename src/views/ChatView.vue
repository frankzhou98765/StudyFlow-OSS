<script setup lang="ts">
import ConversationPane from '../components/ConversationPane.vue';
defineProps<{scopeSetId:string}>();
</script>
<template>
  <div class="chat-view">
    <h1 class="sr-only">AI 对话</h1>
    <ConversationPane :scope-set-id="scopeSetId"/>
  </div>
</template>

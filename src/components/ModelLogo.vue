<script setup lang="ts">
import deepseek from '../assets/models/deepseek.svg';
import qwen from '../assets/models/qwen.png';
import kimi from '../assets/models/kimi.png';
import glm from '../assets/models/glm.png';
import doubao from '../assets/models/doubao.png';
defineProps<{provider:string}>();
const icons:Record<string,string>={deepseek,qwen,kimi,glm,doubao};
</script>
<template><span class="model-logo" :data-brand="provider"><img :src="icons[provider]" alt=""></span></template>
<style scoped>
.model-logo{display:inline-grid;place-items:center;width:1.12em;height:1.12em;flex:none;overflow:hidden;border-radius:4px;background:#eaf0ff}
.model-logo img{width:100%;height:100%;object-fit:contain}.model-logo[data-brand=deepseek] img,.model-logo[data-brand=qwen] img{width:84%;height:84%}
.model-logo[data-brand=kimi],.model-logo[data-brand=glm]{background:#292929}.model-logo[data-brand=doubao]{border-radius:50%}
</style>

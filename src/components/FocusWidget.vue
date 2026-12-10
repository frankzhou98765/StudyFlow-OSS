<script setup lang="ts">
import { computed } from 'vue';
import { Timer } from 'lucide-vue-next';
import { useTaskFocus } from '../composables/useTaskFocus';
import { focusClock } from '../focus';
withDefaults(defineProps<{variant?:'collapsed'|'mobile'}>(),{variant:'collapsed'});
const f=useTaskFocus();
const {session,status,countdown,label,settings,error,syncError}=f;
const time=computed(()=>session.value?(status.value==='finished'?'00:00':countdown.value):focusClock(settings.value.focus_minutes*60));
const caption=computed(()=>error.value||syncError.value?'同步异常，点击查看':session.value?label.value:'准备好，专注一会儿');
</script>
<template>
  <section :class="['focus-widget',`focus-widget-${variant}`,{'focus-widget-review':status==='review','focus-widget-error':error||syncError}]" aria-label="专注计时组件">
    <button class="focus-widget-collapsed-button" aria-label="展开专注计时器" aria-haspopup="dialog" :title="`专注计时 · ${time} · ${caption}`" @click="f.show"><Timer :size="20"/><i v-if="session||error||syncError"/></button>
  </section>
</template>

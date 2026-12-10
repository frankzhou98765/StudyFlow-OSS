<script setup lang="ts">
import { ArrowRight, Check } from 'lucide-vue-next';
import { BellRing, X } from 'lucide-vue-next';
import { useReminders } from '../composables/useReminders';
import { reminderDate } from '../reminders';
const r=useReminders();
const {delivery,busy,error,open}=r;
</script>
<template>
  <aside v-if="delivery&&!open" class="reminder-toast" aria-label="学习到时提醒" role="region">
    <div class="reminder-toast-heading"><span><BellRing :size="15"/>学习时间到了</span><button data-action="dismiss" class="icon-button action-control action-icon" aria-label="本次忽略提醒" :disabled="busy" @click="r.act('dismiss')"><X :size="16"/></button></div>
    <div role="status"><h2>{{ delivery.title }}</h2><p>{{ delivery.set_name }} · {{ reminderDate(delivery.start_at) }}</p></div>
    <p v-if="error" role="alert" class="workspace-error">{{ error }}</p>
    <div class="reminder-toast-actions"><button data-action="nav" class="button primary action-control action-link" :disabled="busy" @click="r.act('start')">{{ delivery.task_id?'去学习':'查看安排' }}<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></button><button data-action="save" v-action-pending="busy" class="button secondary action-control action-primary" :disabled="busy" @click="r.act('snooze',5)"><Check class="action-symbol" :size="15" aria-hidden="true"/>5 分钟后</button><button data-action="dismiss" class="action-control action-link" :disabled="busy" @click="r.act('dismiss')"><X class="action-symbol" :size="15" aria-hidden="true"/>本次忽略</button></div>
  </aside>
</template>

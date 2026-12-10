<script setup lang="ts">defineProps<{daily?:boolean}>();</script>
<template>
  <div class="plan-table-head" :class="{'daily-table-head':daily}" aria-hidden="true">
    <span></span><span v-if="!daily">日期</span><span>学习任务</span><span>完成标准</span><span>预计用时</span><span>操作</span>
  </div>
</template>

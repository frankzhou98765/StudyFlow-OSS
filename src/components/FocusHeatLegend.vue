<script setup lang="ts">
import { bands } from '../focusStatistics';
</script>
<template>
  <div class="stats-legend">
    <span v-for="[tone,label] in [['outside','区间外'],['before','起始日前'],['future','未到日期']]" :key="tone"><i :class="tone"/>{{ label }}</span>
    <slot/>
    <span class="stats-scale-label">每日专注（分钟）</span>
    <span v-for="(band,i) in bands" :key="band"><i :class="'level-'+i"/>{{ band }}</span>
  </div>
</template>

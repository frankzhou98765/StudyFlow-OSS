<script setup lang="ts">
import { useRoute } from 'vue-router';
import { registrationOpen } from '../accountState';
import { guestLoginPath, guestRegisterPath } from '../publicEntry';
const route=useRoute();
</script>
<template>
  <section class="panel preference-card" aria-label="保存游客空间">
    <h2>游客账号</h2>
    <div class="set-actions">
      <RouterLink v-if="registrationOpen" class="button primary" :to="guestRegisterPath(route.fullPath)">注册并保留学习记录</RouterLink>
      <RouterLink class="button secondary" :to="guestLoginPath(route.fullPath)">登录已有账号</RouterLink>
    </div>
  </section>
</template>

<script setup lang="ts">
import {ArrowRight,FolderOpen} from 'lucide-vue-next';
import PublicHeader from '../components/PublicHeader.vue';
</script>
<template>
  <div class="account-gate">
    <PublicHeader compact back-label=""/>
    <main class="account-main">
      <section class="account-card" aria-label="页面未找到">
        <span class="account-symbol"><FolderOpen :size="22"/></span>
        <h1>找不到这个页面</h1>
        <p>此地址可能已更改，可以从学习集继续。</p>
        <RouterLink to="/sets" class="button primary"><ArrowRight :size="15"/>返回我的学习集</RouterLink>
      </section>
    </main>
  </div>
</template>

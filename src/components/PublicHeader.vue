<script setup lang="ts">
import { Layers, Moon, Sun, ArrowLeft } from 'lucide-vue-next';
import { theme, setTheme } from '../theme';
withDefaults(defineProps<{ compact?: boolean; backTo?: string; backLabel?: string }>(), { backTo: '/', backLabel: '返回首页' });
function toggleLandingTheme() { setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'); }
</script>

<template>
  <header v-if="!compact" class="public-header lp-mast">
    <div class="lp-wrap lp-mast-inner">
      <a class="lp-brand" href="#main" aria-label="知序首页"><span class="lp-brand-mark"><Layers aria-hidden="true"/></span><span class="lp-brand-type"><b>知序</b><small>StudyFlow</small></span></a>
      <nav class="lp-main-nav" aria-label="首页导航"><a href="#demo">计划演示</a><a href="#examples">学习场景</a></nav>
      <div class="lp-mast-actions">
        <button type="button" class="lp-icon-button lp-theme" aria-label="切换深浅主题" @click="toggleLandingTheme"><Moon class="lp-moon" aria-hidden="true"/><Sun class="lp-sun" aria-hidden="true"/></button>
        <RouterLink class="lp-login" to="/login">登录</RouterLink>
      </div>
    </div>
  </header>
  <header v-else class="public-header public-compact">
    <RouterLink to="/" class="public-brand" aria-label="知序首页">
      <span class="public-brand-icon"><Layers :size="22" :stroke-width="1.6" /></span>
      <span>知序<small>STUDYFLOW</small></span>
    </RouterLink>
    <div class="public-header-actions">
      <button type="button" class="public-theme" :aria-label="theme==='dark'?'切换浅色':'切换深色'" @click="setTheme(theme==='dark'?'light':'dark')"><Sun v-if="theme==='dark'" :size="18" /><Moon v-else :size="18" /></button>
      <slot name="actions"/><RouterLink v-if="backLabel" :to="backTo" class="public-back"><ArrowLeft :size="15" />{{ backLabel }}</RouterLink>
    </div>
  </header>
</template>

<style scoped>
.public-compact{width:min(1200px,100%);margin:0 auto;min-height:62px;display:flex;align-items:center;justify-content:space-between;gap:16px;padding:8px 0;border-bottom:1px solid var(--border)}
.public-brand{display:flex;align-items:center;gap:10px;color:var(--text);font-size:23px;font-weight:650;letter-spacing:1px;line-height:1.25;flex-shrink:0}
.public-brand-icon{width:42px;height:44px;border-radius:12px;display:grid;place-items:center;background:var(--success-soft);color:var(--success)}
.public-brand small{display:block;font-size:8px;letter-spacing:2px;font-weight:500;margin-top:5px;color:var(--muted)}
.public-header-actions{display:flex;align-items:center;gap:22px}.public-back{font-size:13px;color:var(--text-secondary)}
.public-back:hover{color:var(--text)}.public-theme{width:34px;height:34px;display:grid;place-items:center;color:var(--muted);border-radius:50%}.public-theme:hover{background:var(--surface-raised)}
.public-back{display:flex;gap:6px;align-items:center}
@media(max-width:760px){.public-compact{min-height:80px;padding:16px 0;gap:12px}.public-header-actions{gap:14px}.public-brand{font-size:21px;gap:8px}.public-brand-icon{width:36px;height:39px}}
@media(max-width:360px){.public-header-actions{gap:8px}.public-brand small{font-size:7px;letter-spacing:1.5px}}
@media(max-width:480px){.public-compact{flex-wrap:wrap;row-gap:5px}.public-compact .public-header-actions{margin-left:auto;flex-wrap:wrap;justify-content:flex-end}.public-compact .public-back{white-space:nowrap}}
</style>

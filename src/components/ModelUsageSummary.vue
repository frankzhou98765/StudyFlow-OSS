<script setup lang="ts">
import {ChartColumn} from 'lucide-vue-next';
import type {ModelUsage} from '../workspaceApi';
defineProps<{usage?:ModelUsage}>();
</script>
<template>
 <details data-disclosure="inline" v-fold v-if="usage?.requests" class="model-usage" aria-label="生成用量">
  <summary><ChartColumn :size="16" aria-hidden="true" class="disclosure-icon"/>生成用量 · 已请求 {{ usage.requests }} 次<span v-if="usage.in_progress"> · {{ usage.in_progress }} 次进行中</span></summary>
  <dl><div><dt>已知输入</dt><dd>{{ usage.usage_known?usage.prompt_tokens.toLocaleString():'未返回' }}<template v-if="usage.usage_known"> tokens</template></dd></div><div><dt>已知输出</dt><dd>{{ usage.usage_known?usage.completion_tokens.toLocaleString():'未返回' }}<template v-if="usage.usage_known"> tokens</template></dd></div><div><dt>输入缓存命中</dt><dd>{{ usage.cache_usage_known?usage.prompt_cache_hit_tokens.toLocaleString()+' tokens':'未返回' }}</dd></div><div><dt>失败 / 已停止</dt><dd>{{ usage.failed }} / {{ usage.cancelled }}</dd></div></dl>
  <p>其中 {{ usage.retries||0 }} 次为错误修正或请求重试。</p>
  <p v-if="usage.elapsed_ms!==undefined">请求累计耗时 {{ (usage.elapsed_ms/1000).toFixed(1) }} 秒（并发请求会累加，不等于页面等待时间）。</p>
  <p v-if="usage.unknown_usage">{{ usage.unknown_usage }} 次请求未返回完整用量（含进行中的请求），未按零消耗计算。</p>
  <p>统计保留重试和停止的请求；费用以模型服务商实际账单为准。</p>
 </details>
</template>
<style scoped>
.model-usage{flex-basis:100%;font-size:12px;color:var(--muted,#777);line-height:1.7}.model-usage summary{cursor:pointer}.model-usage dl{display:flex;flex-wrap:wrap;gap:10px 24px;margin:10px 0}.model-usage dl div{min-width:110px}.model-usage dt,.model-usage dd{margin:0}.model-usage dd{color:var(--text,#181818)}.model-usage p{margin:6px 0}
</style>

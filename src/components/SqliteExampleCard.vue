<script setup lang="ts">
import {FileText, KeyRound} from 'lucide-vue-next';
import type { SqliteExample, SqliteCell } from '../sqliteExample';
defineProps<{value: SqliteExample}>();
const cell=(value:SqliteCell)=>value===null?'NULL':String(value);
</script>

<template>
  <section class="sqlite-example" aria-label="SQLite 合成练习与执行结果">
    <h3>{{ value.query_label||'SQLite 合成练习' }}</h3>
    <ol v-if="value.presentation.practice.length" class="sqlite-practice"><li v-for="step in value.presentation.practice" :key="step">{{ step }}</li></ol>
    <section v-for="table in value.input.tables" :key="table.name">
      <h4>输入表：{{ table.name }}</h4>
      <div class="sqlite-table-scroll" tabindex="0" :aria-label="table.name+' 输入数据'"><table><thead><tr><th v-for="column in table.columns" :key="column.name" scope="col">{{ column.name }} <small>{{ column.type }}</small></th></tr></thead><tbody><tr v-for="(row,index) in table.rows" :key="index"><td v-for="(item,i) in row" :key="i">{{ cell(item) }}</td></tr></tbody></table></div>
      <p v-if="!table.rows.length">这张输入表没有数据行。</p>
    </section>
    <details data-disclosure="inline" v-fold><summary><FileText :size="16" aria-hidden="true" class="disclosure-icon"/>在空白 SQLite 练习库准备这些数据</summary><pre><code>{{ value.presentation.setup_sql }}</code></pre></details>
    <h4>本次查询</h4><pre data-testid="sqlite-query"><code>{{ value.input.sql }}</code></pre>
    <h4 data-testid="sqlite-result-status">{{ value.presentation.status }}</h4>
    <p v-if="value.presentation.detail">{{ value.presentation.detail }}</p>
    <div v-if="value.columns.length&&value.rows.length" class="sqlite-table-scroll" tabindex="0" aria-label="实际查询结果"><table><thead><tr><th v-for="(column,i) in value.columns" :key="i" scope="col">{{ column }}</th></tr></thead><tbody><tr v-for="(row,index) in value.rows" :key="index"><td v-for="(item,i) in row" :key="i">{{ cell(item) }}</td></tr></tbody></table></div>
    <p v-if="value.presentation.prediction">{{ value.presentation.prediction }}</p>
    <p class="sqlite-scope">{{ value.presentation.scope }}</p>
    <details data-disclosure="inline" class="sqlite-receipt"><summary><KeyRound :size="16" aria-hidden="true" class="disclosure-icon"/>查看本次输入与查询核对标识</summary><code>{{ value.input_sha256 }}</code></details>
  </section>
</template>

<style scoped>
.sqlite-example{min-width:0;max-width:100%;margin-top:14px;padding:18px;border:1px solid var(--border,#dce2e9);border-radius:14px;background:var(--surface,#fff);font-size:14px;line-height:1.65}
h3{font-size:16px;margin:0 0 12px}h4{font-size:14px;margin:18px 0 8px}.sqlite-practice{padding-left:22px;margin:8px 0}.sqlite-practice li+li{margin-top:8px}
.sqlite-table-scroll{max-width:100%;overflow:auto;border:1px solid var(--border,#dce2e9);border-radius:8px}table{border-collapse:collapse;min-width:100%;font-size:13px}th,td{padding:8px 12px;text-align:left;vertical-align:top;border-bottom:1px solid var(--border,#dce2e9);white-space:pre-wrap;overflow-wrap:anywhere;max-width:320px}th{font-weight:600}small{display:block;font-weight:400;opacity:.7}
pre{max-width:100%;overflow:auto;padding:12px;background:var(--surface-muted,#f3f5f8);border-radius:8px;line-height:1.5;white-space:pre}pre code{font-size:13px}details{margin-top:12px}summary{cursor:pointer}.sqlite-scope{font-size:12px;opacity:.75}.sqlite-receipt{font-size:12px}.sqlite-receipt code{display:block;overflow-wrap:anywhere;margin-top:8px}
@media(max-width:600px){.sqlite-example{padding:12px}th,td{padding:6px 8px}}
</style>

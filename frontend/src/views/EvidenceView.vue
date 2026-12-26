<script setup>
import { onMounted, ref, computed } from 'vue'
import { api, unwrap, formatTime, pct } from '../api/client'
import { useProject } from '../composables/useProject'
import VerdictBadge from '../components/VerdictBadge.vue'
import PageHeader from '../components/PageHeader.vue'
import ErrorBanner from '../components/ErrorBanner.vue'
import JsonBlock from '../components/JsonBlock.vue'

const { activeProjectId } = useProject()
const items = ref([])
const verdict = ref('')
const selected = ref(null)
const error = ref('')

const filtered = computed(() => verdict.value ? items.value.filter((e) => e.verdict === verdict.value) : items.value)

async function load() {
  error.value = ''
  try { items.value = unwrap(await api.get('/evidence/', { project_id: activeProjectId.value })) }
  catch (err) { error.value = err.message }
}
onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="证据包" desc="每步记录请求响应、DOM、控制台与状态；证据不足一律判 unknown">
      <template #actions>
        <select v-model="verdict" style="width:150px">
          <option value="">全部判定</option><option value="pass">pass</option>
          <option value="fail">fail</option><option value="unknown">unknown</option>
        </select>
        <button class="btn" @click="load">刷新</button>
      </template>
    </PageHeader>
    <ErrorBanner :message="error" />

    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">证据记录</h2><span class="card-sub">{{ filtered.length }} / {{ items.length }}</span></div>
        <div class="table-wrap" style="max-height:640px">
          <table><thead><tr><th>#</th><th>契约编号</th><th>判定</th><th>完整度</th><th>原因</th><th>时间</th></tr></thead>
            <tbody>
              <tr v-for="e in filtered.slice().reverse()" :key="e.id" style="cursor:pointer" :style="selected?.id === e.id ? 'background:var(--accent-soft)' : ''" @click="selected = e">
                <td class="mono">{{ e.id }}</td>
                <td class="mono">{{ e.contract_id }}</td>
                <td><VerdictBadge :verdict="e.verdict" /></td>
                <td>{{ pct(e.completeness) }}</td>
                <td class="small truncate">{{ (e.reasons || []).join('；') || '—' }}</td>
                <td class="small muted nowrap">{{ formatTime(e.created_at) }}</td>
              </tr>
              <tr v-if="!filtered.length"><td colspan="6" class="empty">暂无证据包</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-head"><h2 class="card-title">证据详情</h2></div>
        <div v-if="!selected" class="empty">点击左侧任一证据包查看步骤明细</div>
        <div v-else>
          <dl class="detail-grid" style="margin-bottom:14px">
            <dt>契约</dt><dd class="mono">{{ selected.contract_id }} · {{ selected.contract_title }}</dd>
            <dt>判定</dt><dd><VerdictBadge :verdict="selected.verdict" /></dd>
            <dt>完整度</dt><dd>{{ pct(selected.completeness) }}</dd>
            <dt>判定依据</dt><dd>{{ (selected.reasons || []).join('；') || '—' }}</dd>
            <dt>截图</dt><dd class="mono small">{{ selected.screenshot_path || '—' }}</dd>
          </dl>
          <div class="card-title" style="margin-bottom:8px">步骤轨迹（{{ (selected.steps || []).length }}）</div>
          <div class="table-wrap" style="margin-bottom:14px">
            <table><thead><tr><th>步骤</th><th>状态</th><th>证据</th></tr></thead>
              <tbody>
                <tr v-for="(s, i) in (selected.steps || [])" :key="i">
                  <td class="mono">{{ s.name || s.action || `step-${i + 1}` }}</td>
                  <td><span class="badge" :class="`badge-${s.status === 'passed' ? 'pass' : s.status === 'failed' ? 'fail' : 'unknown'}`">{{ s.status }}</span></td>
                  <td class="small"><span v-if="s.error" style="color:var(--fail)">{{ s.error }}</span><span v-else class="mono muted">{{ JSON.stringify(s.state || {}).slice(0, 160) }}</span></td>
                </tr>
                <tr v-if="!(selected.steps || []).length"><td colspan="3" class="empty">无步骤明细</td></tr>
              </tbody>
            </table>
          </div>
          <div v-if="selected.request_response" class="card-title" style="margin-bottom:8px">请求与响应</div>
          <JsonBlock v-if="selected.request_response" :value="selected.request_response" style="margin-bottom:12px" />
          <div v-if="selected.dom_snapshot" class="card-title" style="margin-bottom:8px">DOM 快照</div>
          <JsonBlock v-if="selected.dom_snapshot" :value="selected.dom_snapshot" style="margin-bottom:12px" />
          <div v-if="selected.console_logs?.length" class="card-title" style="margin-bottom:8px">控制台</div>
          <JsonBlock v-if="selected.console_logs?.length" :value="selected.console_logs" style="margin-bottom:12px" />
          <div v-if="selected.app_state" class="card-title" style="margin-bottom:8px">应用状态</div>
          <JsonBlock v-if="selected.app_state" :value="selected.app_state" />
        </div>
      </div>
    </div>
  </div>
</template>

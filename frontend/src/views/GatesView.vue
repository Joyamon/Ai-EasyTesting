<script setup>
import { onMounted, ref } from 'vue'
import { api, unwrap, formatTime } from '../api/client'
import { useProject } from '../composables/useProject'
import VerdictBadge from '../components/VerdictBadge.vue'
import PageHeader from '../components/PageHeader.vue'
import ErrorBanner from '../components/ErrorBanner.vue'
import JsonBlock from '../components/JsonBlock.vue'

const { activeProjectId } = useProject()
const gates = ref([])
const evaluations = ref([])
const error = ref('')
const notice = ref('')
const form = ref({ gate_id: '', metrics: '', results: '' })
const outcome = ref(null)

async function load() {
  error.value = ''
  try {
    const [g, e] = await Promise.all([
      api.get('/gates/', { project_id: activeProjectId.value }),
      api.get('/gate-evaluations/', { project_id: activeProjectId.value }),
    ])
    gates.value = unwrap(g)
    evaluations.value = unwrap(e)
  } catch (err) { error.value = err.message }
}

async function evaluate() {
  error.value = ''; notice.value = ''; outcome.value = null
  try {
    const body = {}
    if (form.value.gate_id) body.gate_id = Number(form.value.gate_id)
    if (form.value.metrics.trim()) body.metrics = JSON.parse(form.value.metrics)
    if (form.value.results.trim()) body.results = JSON.parse(form.value.results)
    const gate = gates.value.find((g) => g.id === Number(form.value.gate_id)) || gates.value[0]
    if (!gate) throw new Error('请先配置质量门禁')
    outcome.value = await api.post(`/gates/${gate.id}/evaluate/`, body)
    await load()
  } catch (err) { error.value = err.message }
}
onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="质量门禁" desc="通过率、P0 失败、unknown 率、证据完整度与 flaky 率阈值判定">
      <template #actions><button class="btn" @click="load">刷新</button></template>
    </PageHeader>
    <ErrorBanner :message="error" />
    <div v-if="notice" class="alert alert-ok">{{ notice }}</div>

    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">门禁配置</h2><span class="card-sub">{{ gates.length }} 条</span></div>
        <div v-for="g in gates" :key="g.id" class="alert alert-info">
          <div><strong>{{ g.name }}</strong> <span class="badge" :class="g.is_active ? 'badge-pass' : 'badge-unknown'">{{ g.is_active ? '启用' : '停用' }}</span> <span class="small muted">#{{ g.id }} · {{ g.gate_type }}</span></div>
          <JsonBlock :value="g.rules" style="margin-top:8px" />
        </div>
        <div v-if="!gates.length" class="empty">当前项目暂无门禁配置</div>
      </div>
      <div class="card">
        <div class="card-head"><h2 class="card-title">手动评估门禁</h2></div>
        <label class="field"><span>门禁</span>
          <select v-model="form.gate_id"><option value="">使用项目启用门禁</option><option v-for="g in gates" :key="g.id" :value="g.id">{{ g.name }}</option></select>
        </label>
        <label class="field"><span>指标 JSON（可选，留空则使用项目最新证据包）</span>
          <textarea v-model="form.metrics" placeholder='{"total": 10, "passed": 9, "failed": 0, "unknown": 1}'></textarea>
        </label>
        <label class="field"><span>结果明细 JSON（可选，用于生成 JUnit）</span>
          <textarea v-model="form.results" placeholder='[{"id":"API-001","title":"创建订单","verdict":"pass"}]'></textarea>
        </label>
        <button class="btn btn-primary" @click="evaluate">执行评估</button>
        <div v-if="outcome" style="margin-top:14px">
          <div class="alert alert-info">评估判定：<VerdictBadge :verdict="outcome.verdict" /></div>
          <div class="table-wrap" style="margin-bottom:10px">
            <table><thead><tr><th>规则</th><th>结果</th><th>判定</th><th>说明</th></tr></thead>
              <tbody>
                <tr v-for="(c, i) in (outcome.checks || [])" :key="i">
                  <td class="mono">{{ c.rule }}</td>
                  <td><span class="badge" :class="c.ok ? 'badge-pass' : 'badge-fail'">{{ c.ok ? '通过' : '未通过' }}</span></td>
                  <td><VerdictBadge :verdict="c.verdict" /></td>
                  <td class="small">{{ c.detail }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="card-title" style="margin-bottom:6px">指标</div>
          <JsonBlock :value="outcome.metrics" />
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><h2 class="card-title">评估历史</h2><span class="card-sub">{{ evaluations.length }} 条</span></div>
      <div class="table-wrap">
        <table><thead><tr><th>#</th><th>门禁</th><th>判定</th><th>指标</th><th>时间</th></tr></thead>
          <tbody>
            <tr v-for="e in evaluations.slice().reverse()" :key="e.id">
              <td class="mono">{{ e.id }}</td>
              <td>#{{ e.gate }}</td>
              <td><VerdictBadge :verdict="e.verdict" /></td>
              <td class="small mono truncate">{{ JSON.stringify(e.metrics || {}) }}</td>
              <td class="small muted nowrap">{{ formatTime(e.created_at) }}</td>
            </tr>
            <tr v-if="!evaluations.length"><td colspan="5" class="empty">暂无评估记录</td></tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

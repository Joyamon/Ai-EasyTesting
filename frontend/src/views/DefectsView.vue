<script setup>
import { onMounted, ref, watch } from 'vue'
import { api, unwrap, formatTime } from '../api/client'
import { useProject } from '../composables/useProject'
import VerdictBadge from '../components/VerdictBadge.vue'
import PageHeader from '../components/PageHeader.vue'
import ErrorBanner from '../components/ErrorBanner.vue'
import JsonBlock from '../components/JsonBlock.vue'

const { activeProjectId } = useProject()
const defects = ref([])
const contracts = ref([])
const gates = ref([])
const error = ref('')
const notice = ref('')
const busy = ref(false)
const filters = ref({ status: '', category: '' })
const reportForm = ref({ contract_id: '', severity: 'P2', reason: '' })
const verifyForm = ref({ contract_ids: '', gate_id: '', base_url: '' })
const verifyOutcome = ref(null)

async function load() {
  error.value = ''
  try {
    const pid = activeProjectId.value
    if (!pid) { defects.value = []; contracts.value = []; gates.value = []; return }
    const [d, c, g] = await Promise.all([
      api.get('/defects/', {
        project_id: pid,
        status: filters.value.status,
        category: filters.value.category,
      }),
      api.get('/contracts/', { project_id: pid }),
      api.get('/gates/', { project_id: pid }),
    ])
    defects.value = unwrap(d)
    contracts.value = unwrap(c)
    gates.value = unwrap(g)
  } catch (err) { error.value = err.message }
}

async function report() {
  error.value = ''; notice.value = ''
  try {
    const body = {
      project_id: activeProjectId.value,
      severity: reportForm.value.severity,
      reason: reportForm.value.reason.trim(),
    }
    if (reportForm.value.contract_id) body.contract_id = reportForm.value.contract_id
    const res = await api.post('/defects/report/', body)
    notice.value = `缺陷已按 256-bit 指纹去重：#${res.id}（出现 ${res.occurrences} 次，${res.auto_created ? '自动' : '人工'}上报）`
    reportForm.value.reason = ''
    await load()
  } catch (err) { error.value = err.message }
}

async function verify() {
  error.value = ''; verifyOutcome.value = null; busy.value = true
  try {
    const body = { project_id: activeProjectId.value }
    const ids = verifyForm.value.contract_ids.split(/[,，\s]+/).map((s) => s.trim()).filter(Boolean)
    if (ids.length) body.contract_ids = ids
    if (verifyForm.value.gate_id) body.gate_id = Number(verifyForm.value.gate_id)
    if (verifyForm.value.base_url.trim()) body.base_url = verifyForm.value.base_url.trim()
    verifyOutcome.value = await api.post('/changes/verify/', body)
  } catch (err) { error.value = err.message } finally { busy.value = false }
}

watch(() => [filters.value.status, filters.value.category], load)
onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="缺陷与变更验证" desc="去重指纹缺陷单、二次复现自动提单与编码 Agent 自助变更验证">
      <template #actions><button class="btn" :disabled="busy" @click="load">刷新</button></template>
    </PageHeader>
    <ErrorBanner :message="error" />
    <div v-if="notice" class="alert alert-ok">{{ notice }}</div>

    <div class="card">
      <div class="card-head"><h2 class="card-title">缺陷单</h2><span class="card-sub">{{ defects.length }} 条</span></div>
      <div class="form-row" style="margin-bottom:12px">
        <label class="field"><span>状态筛选</span>
          <select v-model="filters.status">
            <option value="">全部</option><option value="open">open</option>
            <option value="triaged">triaged</option><option value="fixed">fixed</option>
            <option value="closed">closed</option><option value="dismissed">dismissed</option>
          </select>
        </label>
        <label class="field"><span>归因类别筛选</span>
          <select v-model="filters.category">
            <option value="">全部</option><option value="product_bug">product_bug</option>
            <option value="stale_case">stale_case</option><option value="env_issue">env_issue</option>
            <option value="flaky">flaky</option><option value="unknown">unknown</option>
          </select>
        </label>
      </div>
      <div class="table-wrap">
        <table><thead><tr><th>#</th><th>标题 / 原因</th><th>契约</th><th>归因</th><th>级别</th><th>状态</th><th>复现</th><th>来源</th><th>指纹</th></tr></thead>
          <tbody>
            <tr v-for="d in defects" :key="d.id">
              <td class="mono">{{ d.id }}</td>
              <td><strong>{{ d.title }}</strong><div class="small muted truncate">{{ d.reason }}</div></td>
              <td class="mono">{{ d.contract_id || '—' }}</td>
              <td class="mono small">{{ d.category }}</td>
              <td><span class="badge" :class="d.severity === 'P0' ? 'badge-fail' : 'badge-warn'">{{ d.severity }}</span></td>
              <td><span class="badge" :class="`badge-${d.status}`">{{ d.status }}</span></td>
              <td class="nowrap">{{ d.occurrences }} 次</td>
              <td><span class="badge" :class="d.auto_created ? 'badge-info' : 'badge-unknown'">{{ d.auto_created ? '自动' : '人工' }}</span></td>
              <td class="mono small" :title="d.fingerprint">{{ (d.fingerprint || '').slice(0, 12) }}…</td>
            </tr>
            <tr v-if="!defects.length"><td colspan="9" class="empty">当前项目暂无缺陷单</td></tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">人工上报缺陷</h2><span class="card-sub">稳定指纹去重，累计复现次数</span></div>
        <div class="form-row">
          <label class="field"><span>关联契约编号（可选）</span>
            <select v-model="reportForm.contract_id">
              <option value="">不关联</option>
              <option v-for="c in contracts" :key="c.id" :value="c.contract_id">{{ c.contract_id }} · {{ c.title }}</option>
            </select>
          </label>
          <label class="field"><span>严重级别</span>
            <select v-model="reportForm.severity">
              <option value="P0">P0</option><option value="P1">P1</option>
              <option value="P2">P2</option><option value="P3">P3</option>
            </select>
          </label>
        </div>
        <label class="field"><span>缺陷原因</span>
          <textarea v-model="reportForm.reason" placeholder="描述失败现象与期望差异"></textarea>
        </label>
        <button class="btn btn-primary" :disabled="!reportForm.reason.trim()" @click="report">上报缺陷</button>
      </div>

      <div class="card">
        <div class="card-head"><h2 class="card-title">变更自助验证</h2><span class="card-sub">零 LLM 回放 + 门禁 + JUnit</span></div>
        <label class="field"><span>目标契约编号（逗号分隔，留空验证项目全部生效契约）</span>
          <input v-model="verifyForm.contract_ids" type="text" placeholder="API-001, API-002" />
        </label>
        <div class="form-row">
          <label class="field"><span>门禁（可选）</span>
            <select v-model="verifyForm.gate_id">
              <option value="">项目启用门禁</option>
              <option v-for="g in gates" :key="g.id" :value="g.id">{{ g.name }}</option>
            </select>
          </label>
          <label class="field"><span>base_url（可选）</span>
            <input v-model="verifyForm.base_url" type="text" placeholder="http://127.0.0.1:8080" />
          </label>
        </div>
        <button class="btn btn-primary" :disabled="busy" @click="verify">执行变更验证</button>
      </div>
    </div>

    <div v-if="verifyOutcome" class="card">
      <div class="card-head">
        <h2 class="card-title">变更验证结果</h2>
        <div class="btn-row">
          <VerdictBadge :verdict="verifyOutcome.verdict" />
          <span class="small muted">门禁：<VerdictBadge :verdict="verifyOutcome.gate_verdict" /></span>
          <span class="small muted">TaskRun #{{ verifyOutcome.task_run_id }}</span>
        </div>
      </div>
      <div v-if="verifyOutcome.reasons?.length" class="alert alert-info">{{ verifyOutcome.reasons.join('；') }}</div>
      <div class="card-title" style="margin-bottom:6px">回放明细</div>
      <div class="table-wrap" style="margin-bottom:14px">
        <table><thead><tr><th>契约编号</th><th>判定</th><th>原因</th></tr></thead>
          <tbody>
            <tr v-for="(r, i) in (verifyOutcome.replays || [])" :key="i">
              <td class="mono">{{ r.contract_id }}</td>
              <td><VerdictBadge :verdict="r.verdict" /></td>
              <td class="small">{{ (r.reasons || []).join('；') }}</td>
            </tr>
            <tr v-if="!(verifyOutcome.replays || []).length"><td colspan="3" class="empty">无回放记录</td></tr>
          </tbody>
        </table>
      </div>
      <div class="grid grid-2">
        <div><div class="card-title" style="margin-bottom:6px">门禁检查</div><JsonBlock :value="verifyOutcome.checks" /></div>
        <div><div class="card-title" style="margin-bottom:6px">JUnit XML</div><pre class="code">{{ verifyOutcome.junit || '' }}</pre></div>
      </div>
    </div>
  </div>
</template>

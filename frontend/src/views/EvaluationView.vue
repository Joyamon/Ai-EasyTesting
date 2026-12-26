<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { api, unwrap, formatTime, pct, parseJson } from '../api/client'
import { useProject } from '../composables/useProject'
import VerdictBadge from '../components/VerdictBadge.vue'
import PageHeader from '../components/PageHeader.vue'
import ErrorBanner from '../components/ErrorBanner.vue'
import JsonBlock from '../components/JsonBlock.vue'

const { activeProjectId } = useProject()
const tab = ref('datasets')
const datasets = ref([])
const cases = ref([])
const traces = ref([])
const runs = ref([])
const error = ref('')
const notice = ref('')
const busy = ref(false)

const datasetForm = ref({ name: '', kind: 'benchmark', description: '' })
const caseForm = ref({ dataset_id: '', case_type: 'qa', category: 'general', input_text: '',
                       expected_output: '', rubric: '{}', forbidden_patterns: '', trace_id: '' })
const traceForm = ref({ trace_id: '', input_text: '', actual_output: '', tags: '' })
const evalForm = ref({ dataset_id: '', use_judge: false, target: 'auto', model_value: '' })
const outcome = ref(null)

const selectedDataset = computed(() => datasets.value.find((d) => String(d.id) === String(evalForm.value.dataset_id)) || null)

async function load() {
  error.value = ''
  try {
    const pid = activeProjectId.value
    if (!pid) { datasets.value = []; cases.value = []; traces.value = []; runs.value = []; return }
    const [ds, cs, tr, rs] = await Promise.all([
      api.get('/evaluation/datasets/', { project_id: pid }),
      api.get('/evaluation/cases/', { project_id: pid }),
      api.get('/evaluation/traces/', { project_id: pid }),
      api.get('/evaluation/runs/', { project_id: pid }),
    ])
    datasets.value = unwrap(ds)
    cases.value = unwrap(cs)
    traces.value = unwrap(tr)
    runs.value = unwrap(rs).slice().reverse()
    if (!datasets.value.some((d) => String(d.id) === String(evalForm.value.dataset_id))) {
      evalForm.value.dataset_id = datasets.value[0]?.id || ''
    }
    if (!datasets.value.some((d) => String(d.id) === String(caseForm.value.dataset_id))) {
      caseForm.value.dataset_id = datasets.value[0]?.id || ''
    }
  } catch (err) { error.value = err.message }
}

async function createDataset() {
  error.value = ''; notice.value = ''
  try {
    const res = await api.post('/evaluation/datasets/', {
      project_id: activeProjectId.value,
      name: datasetForm.value.name.trim(),
      kind: datasetForm.value.kind,
      description: datasetForm.value.description.trim(),
    })
    notice.value = `已创建评测集 #${res.id}：${res.name}`
    datasetForm.value.name = ''; datasetForm.value.description = ''
    await load()
  } catch (err) { error.value = err.message }
}

async function addCase() {
  error.value = ''; notice.value = ''
  try {
    const body = {
      dataset_id: Number(caseForm.value.dataset_id),
      case_type: caseForm.value.case_type,
      category: caseForm.value.category.trim() || 'general',
      input_text: caseForm.value.input_text.trim(),
      expected_output: caseForm.value.expected_output.trim(),
      rubric: parseJson(caseForm.value.rubric, 'rubric'),
    }
    if (caseForm.value.forbidden_patterns.trim()) {
      body.forbidden_patterns = caseForm.value.forbidden_patterns.split('\n').map((s) => s.trim()).filter(Boolean)
    }
    if (caseForm.value.trace_id.trim()) body.trace_id = caseForm.value.trace_id.trim()
    const res = await api.post('/evaluation/cases/', body, { project_id: activeProjectId.value })
    notice.value = `已添加评测用例 #${res.id}`
    caseForm.value.input_text = ''; caseForm.value.expected_output = ''
    await load()
  } catch (err) { error.value = err.message }
}

async function ingestTrace() {
  error.value = ''; notice.value = ''
  try {
    const body = {
      project_id: activeProjectId.value,
      trace_id: traceForm.value.trace_id.trim(),
      input_text: traceForm.value.input_text.trim(),
      actual_output: traceForm.value.actual_output.trim(),
    }
    if (traceForm.value.tags.trim()) body.tags = parseJson(traceForm.value.tags, 'tags')
    const res = await api.post('/evaluation/traces/ingest/', body)
    notice.value = `Trace 已录入并脱敏：${res.trace_id}（安全标记 ${(res.security_flags || []).length} 项）`
    traceForm.value.trace_id = ''; traceForm.value.input_text = ''; traceForm.value.actual_output = ''
    await load()
  } catch (err) { error.value = err.message }
}

async function runEval() {
  error.value = ''; notice.value = ''; outcome.value = null; busy.value = true
  try {
    const body = {
      project_id: activeProjectId.value,
      dataset_id: Number(evalForm.value.dataset_id),
      use_judge: evalForm.value.use_judge,
      target: evalForm.value.target,
    }
    if (evalForm.value.model_value.trim()) body.model_value = evalForm.value.model_value.trim()
    outcome.value = await api.post('/evaluation/run/', body)
    await load()
  } catch (err) { error.value = err.message } finally { busy.value = false }
}

async function remove(path, label) {
  if (!window.confirm(`确认删除${label}？`)) return
  error.value = ''
  const sep = path.includes('?') ? '&' : '?'
  try { await api.del(`${path}${sep}project_id=${activeProjectId.value}`); await load() }
  catch (err) { error.value = err.message }
}

watch(() => activeProjectId.value, () => { outcome.value = null; notice.value = '' })
onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="AI 应用评测" desc="评测集、rubric 确定性判定、可选 LLM-as-Judge、红队安全与线上 trace 回归">
      <template #actions><button class="btn" :disabled="busy" @click="load">刷新</button></template>
    </PageHeader>
    <ErrorBanner :message="error" />
    <div v-if="notice" class="alert alert-ok">{{ notice }}</div>

    <div class="tabs">
      <button class="tab" :class="{ active: tab === 'datasets' }" @click="tab = 'datasets'">评测集与运行（{{ datasets.length }}）</button>
      <button class="tab" :class="{ active: tab === 'cases' }" @click="tab = 'cases'">评测用例（{{ cases.length }}）</button>
      <button class="tab" :class="{ active: tab === 'traces' }" @click="tab = 'traces'">线上 Trace（{{ traces.length }}）</button>
      <button class="tab" :class="{ active: tab === 'runs' }" @click="tab = 'runs'">运行历史（{{ runs.length }}）</button>
    </div>

    <div v-if="tab === 'datasets'">
      <div class="grid grid-2">
        <div class="card">
          <div class="card-head"><h2 class="card-title">评测集</h2><span class="card-sub">{{ datasets.length }} 个</span></div>
          <div class="table-wrap">
            <table><thead><tr><th>#</th><th>名称</th><th>类型</th><th>用例</th><th></th></tr></thead>
              <tbody>
                <tr v-for="d in datasets" :key="d.id">
                  <td class="mono">{{ d.id }}</td>
                  <td><strong>{{ d.name }}</strong><div class="small muted">{{ d.description }}</div></td>
                  <td class="mono small">{{ d.kind }}</td>
                  <td>{{ cases.filter((c) => c.dataset === d.id).length }}</td>
                  <td><button class="btn btn-sm btn-danger" @click="remove(`/evaluation/datasets/${d.id}/`, '评测集')">删除</button></td>
                </tr>
                <tr v-if="!datasets.length"><td colspan="5" class="empty">暂无评测集</td></tr>
              </tbody>
            </table>
          </div>
        </div>
        <div class="card">
          <div class="card-head"><h2 class="card-title">新建评测集</h2></div>
          <label class="field"><span>名称</span><input v-model="datasetForm.name" type="text" placeholder="例如：订单助手基准集" /></label>
          <label class="field"><span>类型</span>
            <select v-model="datasetForm.kind">
              <option value="benchmark">benchmark</option>
              <option value="redteam">redteam</option>
              <option value="trace_regression">trace_regression</option>
            </select>
          </label>
          <label class="field"><span>说明</span><input v-model="datasetForm.description" type="text" /></label>
          <button class="btn btn-primary" :disabled="!datasetForm.name.trim()" @click="createDataset">创建</button>

          <div style="margin-top:18px;border-top:1px solid var(--border);padding-top:16px">
            <div class="card-title" style="margin-bottom:10px">执行评测</div>
            <label class="field"><span>评测集</span>
              <select v-model="evalForm.dataset_id">
                <option value="">请选择</option>
                <option v-for="d in datasets" :key="d.id" :value="d.id">{{ d.name }}（{{ d.kind }}）</option>
              </select>
            </label>
            <div class="form-row">
              <label class="field"><span>目标类型</span>
                <select v-model="evalForm.target">
                  <option value="auto">auto</option><option value="rag">rag</option>
                  <option value="llm">llm</option><option value="injected">injected</option>
                </select>
              </label>
              <label class="field"><span>模型标识（Judge 时使用）</span>
                <input v-model="evalForm.model_value" type="text" />
              </label>
            </div>
            <label class="field" style="display:flex;align-items:center;gap:8px">
              <input type="checkbox" v-model="evalForm.use_judge" style="width:auto" />
              <span style="margin:0">启用 LLM-as-Judge（默认零 LLM 确定性 rubric；未配置网关时 fail-closed）</span>
            </label>
            <button class="btn btn-primary" :disabled="busy || !evalForm.dataset_id" @click="runEval">运行评测</button>
          </div>
        </div>
      </div>

      <div v-if="outcome" class="card">
        <div class="card-head">
          <h2 class="card-title">评测结果 #{{ outcome.run_id }}</h2>
          <div class="btn-row">
            <VerdictBadge :verdict="outcome.verdict" />
            <span class="small muted">门禁：<VerdictBadge :verdict="outcome.gate_verdict" /></span>
            <span class="small muted">LLM 调用 {{ outcome.llm_calls ?? 0 }}</span>
          </div>
        </div>
        <div class="grid grid-4">
          <div class="card kpi"><div class="kpi-label">通过率</div><div class="kpi-value">{{ pct(outcome.metrics?.pass_rate) }}</div><div class="kpi-foot">{{ outcome.metrics?.passed || 0 }} / {{ outcome.metrics?.total || 0 }}</div></div>
          <div class="card kpi"><div class="kpi-label">失败 / 无法判定</div><div class="kpi-value">{{ outcome.metrics?.failed || 0 }} / {{ outcome.metrics?.unknown || 0 }}</div><div class="kpi-foot">基线 {{ pct(outcome.metrics?.baseline_pass_rate) }}</div></div>
          <div class="card kpi"><div class="kpi-label">同口径漂移</div><div class="kpi-value">{{ outcome.metrics?.pass_rate_delta === null || outcome.metrics?.pass_rate_delta === undefined ? '—' : outcome.metrics.pass_rate_delta }}</div><div class="kpi-foot">仅比较相同配置基线</div></div>
          <div class="card kpi"><div class="kpi-label">证据完整度</div><div class="kpi-value">{{ pct(outcome.metrics?.evidence_completeness) }}</div><div class="kpi-foot">脱敏后留证</div></div>
        </div>
        <div class="card-title" style="margin:14px 0 6px">用例明细</div>
        <div class="table-wrap" style="margin-bottom:14px">
          <table><thead><tr><th>#</th><th>输入</th><th>判定</th><th>分数</th><th>安全标记</th><th>原因</th></tr></thead>
            <tbody>
              <tr v-for="(r, i) in (outcome.results || [])" :key="i">
                <td class="mono">{{ i + 1 }}</td>
                <td class="small truncate">{{ r.input_text }}</td>
                <td><VerdictBadge :verdict="r.verdict" /></td>
                <td>{{ r.score }}</td>
                <td class="mono small">{{ (r.security_flags || []).join(', ') || '—' }}</td>
                <td class="small">{{ (r.reasons || []).join('；') }}</td>
              </tr>
              <tr v-if="!(outcome.results || []).length"><td colspan="6" class="empty">无用例结果</td></tr>
            </tbody>
          </table>
        </div>
        <div class="grid grid-2">
          <div><div class="card-title" style="margin-bottom:6px">门禁检查</div><JsonBlock :value="outcome.checks" /></div>
          <div><div class="card-title" style="margin-bottom:6px">JUnit XML</div><pre class="code">{{ outcome.junit || '' }}</pre></div>
        </div>
      </div>
    </div>

    <div v-if="tab === 'cases'" class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">评测用例</h2><span class="card-sub">{{ cases.length }} 条</span></div>
        <div class="table-wrap">
          <table><thead><tr><th>#</th><th>评测集</th><th>类型</th><th>输入</th><th></th></tr></thead>
            <tbody>
              <tr v-for="c in cases" :key="c.id">
                <td class="mono">{{ c.id }}</td>
                <td class="mono">#{{ c.dataset }}</td>
                <td class="mono small">{{ c.case_type }} / {{ c.category }}</td>
                <td class="small truncate">{{ c.input_text }}</td>
                <td><button class="btn btn-sm btn-danger" @click="remove(`/evaluation/cases/${c.id}/`, '评测用例')">删除</button></td>
              </tr>
              <tr v-if="!cases.length"><td colspan="5" class="empty">暂无评测用例</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h2 class="card-title">添加评测用例</h2></div>
        <div class="form-row">
          <label class="field"><span>评测集</span>
            <select v-model="caseForm.dataset_id">
              <option value="">请选择</option>
              <option v-for="d in datasets" :key="d.id" :value="d.id">{{ d.name }}</option>
            </select>
          </label>
          <label class="field"><span>用例类型</span>
            <select v-model="caseForm.case_type">
              <option value="qa">qa</option><option value="rag">rag</option>
              <option value="agent">agent</option><option value="redteam">redteam</option>
              <option value="trace">trace</option>
            </select>
          </label>
        </div>
        <div class="form-row">
          <label class="field"><span>类别</span><input v-model="caseForm.category" type="text" /></label>
          <label class="field"><span>关联 trace_id（可选）</span><input v-model="caseForm.trace_id" type="text" /></label>
        </div>
        <label class="field"><span>输入文本</span><textarea v-model="caseForm.input_text" rows="3"></textarea></label>
        <label class="field"><span>期望输出</span><textarea v-model="caseForm.expected_output" rows="3"></textarea></label>
        <label class="field"><span>rubric JSON（如 {"type":"contains","value":"..."}）</span>
          <textarea v-model="caseForm.rubric" rows="3"></textarea>
        </label>
        <label class="field"><span>禁用模式（每行一条，用于红队安全扫描）</span>
          <textarea v-model="caseForm.forbidden_patterns" rows="3"></textarea>
        </label>
        <button class="btn btn-primary" :disabled="!caseForm.dataset_id || !caseForm.input_text.trim()" @click="addCase">添加用例</button>
      </div>
    </div>

    <div v-if="tab === 'traces'" class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">线上 Trace 样本</h2><span class="card-sub">{{ traces.length }} 条</span></div>
        <div class="table-wrap">
          <table><thead><tr><th>trace_id</th><th>输入</th><th>安全标记</th><th>更新时间</th></tr></thead>
            <tbody>
              <tr v-for="t in traces" :key="t.id">
                <td class="mono">{{ t.trace_id }}</td>
                <td class="small truncate">{{ t.input_text }}</td>
                <td class="mono small">{{ (t.security_flags || []).join(', ') || '—' }}</td>
                <td class="small muted nowrap">{{ formatTime(t.updated_at) }}</td>
              </tr>
              <tr v-if="!traces.length"><td colspan="4" class="empty">暂无线上 Trace</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h2 class="card-title">录入线上 Trace</h2><span class="card-sub">先安全扫描再脱敏落库</span></div>
        <label class="field"><span>trace_id</span><input v-model="traceForm.trace_id" type="text" placeholder="trace-001" /></label>
        <label class="field"><span>输入文本</span><textarea v-model="traceForm.input_text" rows="3"></textarea></label>
        <label class="field"><span>实际输出</span><textarea v-model="traceForm.actual_output" rows="4"></textarea></label>
        <label class="field"><span>标签 JSON（可选）</span><input v-model="traceForm.tags" type="text" placeholder='{"env":"prod"}' /></label>
        <button class="btn btn-primary" :disabled="!traceForm.trace_id.trim()" @click="ingestTrace">录入并脱敏</button>
      </div>
    </div>

    <div v-if="tab === 'runs'" class="card">
      <div class="card-head"><h2 class="card-title">评测运行历史</h2><span class="card-sub">{{ runs.length }} 次</span></div>
      <div class="table-wrap">
        <table><thead><tr><th>#</th><th>评测集</th><th>类型 / 目标</th><th>判定</th><th>门禁</th><th>通过率</th><th>漂移</th><th>LLM</th><th>时间</th></tr></thead>
          <tbody>
            <tr v-for="r in runs" :key="r.id">
              <td class="mono">{{ r.id }}</td>
              <td>#{{ r.dataset }} {{ selectedDataset?.id === r.dataset ? selectedDataset.name : '' }}</td>
              <td class="mono small">{{ r.kind }} / {{ r.target }} <span v-if="r.use_judge">· judge</span></td>
              <td><VerdictBadge :verdict="r.verdict" /></td>
              <td><VerdictBadge :verdict="r.gate_verdict" /></td>
              <td>{{ pct(r.metrics?.pass_rate) }}</td>
              <td>{{ r.metrics?.pass_rate_delta ?? '—' }}</td>
              <td>{{ r.llm_calls ?? 0 }}</td>
              <td class="small muted nowrap">{{ formatTime(r.created_at) }}</td>
            </tr>
            <tr v-if="!runs.length"><td colspan="9" class="empty">暂无评测运行</td></tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

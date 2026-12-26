<script setup>
import { onMounted, ref } from 'vue'
import { api, unwrap, formatTime, pct, parseJson } from '../api/client'
import { useProject } from '../composables/useProject'
import VerdictBadge from '../components/VerdictBadge.vue'
import PageHeader from '../components/PageHeader.vue'
import ErrorBanner from '../components/ErrorBanner.vue'
import JsonBlock from '../components/JsonBlock.vue'

const { activeProjectId } = useProject()
const requirements = ref([])
const gates = ref([])
const analysis = ref(null)
const taskRuns = ref([])
const agentRuns = ref([])
const error = ref('')
const busy = ref(false)

const form = ref({ requirement_id: '', mode: 'rule_based', base_url: '', model_value: '' })
const pipelineOutcome = ref(null)

const agentTypes = ['planner', 'generator', 'runner', 'analyzer', 'healer', 'optimizer']
const agentForm = ref({ agent_type: 'analyzer', context: '{}', model_value: '' })
const agentOutcome = ref(null)

async function load() {
  error.value = ''
  try {
    const pid = activeProjectId.value
    if (!pid) { analysis.value = null; return }
    const [reqs, gs, an, runs, aruns] = await Promise.all([
      api.get('/requirements/', { project_id: pid }),
      api.get('/gates/', { project_id: pid }),
      api.get('/analysis/', { project_id: pid }),
      api.get('/task-runs/', { project_id: pid }),
      api.get('/agent-runs/', { project_id: pid }),
    ])
    requirements.value = unwrap(reqs)
    gates.value = unwrap(gs)
    analysis.value = an
    taskRuns.value = unwrap(runs).slice().reverse()
    agentRuns.value = unwrap(aruns).slice().reverse()
    if (!requirements.value.some((r) => String(r.id) === String(form.value.requirement_id))) {
      form.value.requirement_id = requirements.value[0]?.id || ''
    }
  } catch (err) { error.value = err.message }
}

async function runPipeline() {
  error.value = ''
  pipelineOutcome.value = null
  busy.value = true
  try {
    const body = {
      project_id: activeProjectId.value,
      requirement_id: Number(form.value.requirement_id),
      mode: form.value.mode,
    }
    if (form.value.base_url.trim()) body.base_url = form.value.base_url.trim()
    if (form.value.model_value.trim()) body.model_value = form.value.model_value.trim()
    pipelineOutcome.value = await api.post('/pipeline/run/', body)
    await load()
  } catch (err) { error.value = err.message } finally { busy.value = false }
}

async function runAgent() {
  error.value = ''
  agentOutcome.value = null
  busy.value = true
  try {
    const body = {
      agent_type: agentForm.value.agent_type,
      project_id: activeProjectId.value,
      context: parseJson(agentForm.value.context, 'Agent context'),
    }
    if (agentForm.value.model_value.trim()) body.model_value = agentForm.value.model_value.trim()
    agentOutcome.value = await api.post('/agents/run/', body)
    await load()
  } catch (err) { error.value = err.message } finally { busy.value = false }
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="执行与诊断" desc="需求到门禁的端到端闭环、六类 Agent 单点调度与 flaky / 失败归因诊断">
      <template #actions><button class="btn" :disabled="busy" @click="load">刷新</button></template>
    </PageHeader>
    <ErrorBanner :message="error" />

    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">端到端闭环（P0 Pipeline）</h2><span class="card-sub">需求 → 知识检索 → 契约生成 → 回放 → 门禁</span></div>
        <label class="field"><span>需求</span>
          <select v-model="form.requirement_id">
            <option value="">请选择需求</option>
            <option v-for="r in requirements" :key="r.id" :value="r.id">{{ r.code || `#${r.id}` }} · {{ r.title }}</option>
          </select>
        </label>
        <div class="form-row">
          <label class="field"><span>生成模式</span>
            <select v-model="form.mode">
              <option value="rule_based">rule_based（零 LLM）</option>
              <option value="llm">llm</option>
              <option value="hybrid">hybrid</option>
            </select>
          </label>
          <label class="field"><span>base_url（UI 回放时需要）</span>
            <input v-model="form.base_url" type="text" placeholder="http://127.0.0.1:8080" />
          </label>
          <label class="field"><span>模型标识（可选）</span>
            <input v-model="form.model_value" type="text" placeholder="使用网关默认配置" />
          </label>
        </div>
        <button class="btn btn-primary" :disabled="busy || !form.requirement_id" @click="runPipeline">执行闭环</button>

        <div v-if="pipelineOutcome" style="margin-top:16px">
          <div class="alert alert-info">门禁判定：<VerdictBadge :verdict="pipelineOutcome.gate?.verdict" /> <span class="small muted">TaskRun #{{ (pipelineOutcome.task_runs || []).join(', #') }}</span></div>
          <div class="card-title" style="margin-bottom:6px">契约生成</div>
          <JsonBlock :value="pipelineOutcome.generation" />
          <div class="card-title" style="margin:12px 0 6px">回放结果</div>
          <div class="table-wrap">
            <table><thead><tr><th>契约编号</th><th>标题</th><th>判定</th><th>原因</th></tr></thead>
              <tbody>
                <tr v-for="(r, i) in (pipelineOutcome.replays || [])" :key="i">
                  <td class="mono">{{ r.id }}</td>
                  <td>{{ r.title }}</td>
                  <td><VerdictBadge :verdict="r.verdict" /></td>
                  <td class="small">{{ (r.reasons || []).join('；') }}</td>
                </tr>
                <tr v-if="!(pipelineOutcome.replays || []).length"><td colspan="4" class="empty">本次无契约回放</td></tr>
              </tbody>
            </table>
          </div>
          <div class="card-title" style="margin:12px 0 6px">门禁检查</div>
          <JsonBlock :value="pipelineOutcome.gate" />
        </div>
      </div>

      <div class="card">
        <div class="card-head"><h2 class="card-title">Agent 单点调度</h2><span class="card-sub">六类 Agent 独立执行与留痕</span></div>
        <div class="form-row">
          <label class="field"><span>Agent 类型</span>
            <select v-model="agentForm.agent_type">
              <option v-for="t in agentTypes" :key="t" :value="t">{{ t }}</option>
            </select>
          </label>
          <label class="field"><span>模型标识（可选）</span>
            <input v-model="agentForm.model_value" type="text" placeholder="为空则按 Agent 默认" />
          </label>
        </div>
        <label class="field"><span>上下文 JSON</span>
          <textarea v-model="agentForm.context" rows="6" placeholder='{"failures": [...]}'></textarea>
        </label>
        <button class="btn btn-primary" :disabled="busy" @click="runAgent">执行 Agent</button>
        <div v-if="agentOutcome" style="margin-top:14px">
          <JsonBlock :value="agentOutcome" />
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><h2 class="card-title">Flaky 与失败聚类诊断</h2><span class="card-sub">窗口内同契约 pass/fail 交替计为 flaky，unknown 不计入</span></div>
      <div v-if="analysis" class="grid grid-4">
        <div class="card kpi"><div class="kpi-label">Flaky 率</div><div class="kpi-value">{{ pct(analysis.flaky?.flaky_rate) }}</div><div class="kpi-foot">{{ (analysis.flaky?.flaky_contract_ids || []).length }} / {{ analysis.flaky?.total_contracts || 0 }} 个契约</div></div>
        <div class="card kpi"><div class="kpi-label">通过率</div><div class="kpi-value">{{ pct(analysis.metrics?.total ? analysis.metrics.passed / analysis.metrics.total : null) }}</div><div class="kpi-foot">pass {{ analysis.metrics?.passed || 0 }} / {{ analysis.metrics?.total || 0 }}</div></div>
        <div class="card kpi"><div class="kpi-label">失败 / 无法判定</div><div class="kpi-value">{{ analysis.metrics?.failed || 0 }} / {{ analysis.metrics?.unknown || 0 }}</div><div class="kpi-foot">P0 失败 {{ analysis.metrics?.p0_failed || 0 }}</div></div>
        <div class="card kpi"><div class="kpi-label">证据完整度</div><div class="kpi-value">{{ pct(analysis.metrics?.evidence_completeness) }}</div><div class="kpi-foot">窗口 {{ analysis.flaky?.window || 0 }} 条证据</div></div>
      </div>
      <div v-if="analysis?.flaky?.flaky_contract_ids?.length" class="alert alert-info" style="margin-top:12px">
        Flaky 契约：<span v-for="cid in analysis.flaky.flaky_contract_ids" :key="cid" class="badge badge-warn" style="margin-right:6px">{{ cid }}</span>
      </div>
      <div class="card-title" style="margin:14px 0 8px">失败归因聚类</div>
      <div class="table-wrap">
        <table><thead><tr><th>归因类别</th><th>数量</th><th>涉及契约</th><th>原因摘要</th></tr></thead>
          <tbody>
            <tr v-for="c in (analysis?.clusters || [])" :key="c.category">
              <td class="mono">{{ c.category }}</td>
              <td>{{ c.count }}</td>
              <td class="mono small">{{ (c.case_ids || []).join(', ') }}</td>
              <td class="small">{{ (c.reasons || []).join('；') }}</td>
            </tr>
            <tr v-if="!(analysis?.clusters || []).length"><td colspan="4" class="empty">暂无失败聚类</td></tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">任务运行记录</h2><span class="card-sub">{{ taskRuns.length }} 条</span></div>
        <div class="table-wrap">
          <table><thead><tr><th>#</th><th>类型</th><th>状态</th><th>判定</th><th>创建时间</th></tr></thead>
            <tbody>
              <tr v-for="r in taskRuns" :key="r.id">
                <td class="mono">{{ r.id }}</td>
                <td class="mono">{{ r.task_type }}</td>
                <td><span class="badge" :class="r.status === 'done' ? 'badge-pass' : r.status === 'failed' ? 'badge-fail' : 'badge-unknown'">{{ r.status }}</span></td>
                <td><VerdictBadge :verdict="r.verdict" /></td>
                <td class="small muted nowrap">{{ formatTime(r.created_at) }}</td>
              </tr>
              <tr v-if="!taskRuns.length"><td colspan="5" class="empty">暂无任务运行记录</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h2 class="card-title">Agent 运行记录</h2><span class="card-sub">{{ agentRuns.length }} 条</span></div>
        <div class="table-wrap">
          <table><thead><tr><th>#</th><th>Agent</th><th>LLM 调用</th><th>时间</th></tr></thead>
            <tbody>
              <tr v-for="r in agentRuns" :key="r.id">
                <td class="mono">{{ r.id }}</td>
                <td class="mono">{{ r.agent_type }}</td>
                <td>{{ r.llm_calls ?? 0 }}</td>
                <td class="small muted nowrap">{{ formatTime(r.created_at) }}</td>
              </tr>
              <tr v-if="!agentRuns.length"><td colspan="4" class="empty">暂无 Agent 运行记录</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

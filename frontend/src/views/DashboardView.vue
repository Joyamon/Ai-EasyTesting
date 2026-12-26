<script setup>
import { onMounted, ref, computed } from 'vue'
import { api, unwrap, pct, formatTime } from '../api/client'
import { useProject } from '../composables/useProject'
import VerdictBadge from '../components/VerdictBadge.vue'
import PageHeader from '../components/PageHeader.vue'
import ErrorBanner from '../components/ErrorBanner.vue'

const { activeProjectId } = useProject()
const loading = ref(false)
const error = ref('')
const data = ref({ contracts: [], evidence: [], gates: [], defects: [], evalRuns: [], analysis: {}, tools: [] })

async function load() {
  loading.value = true
  error.value = ''
  const pid = activeProjectId.value
  if (!pid) { loading.value = false; return }
  try {
    const [contracts, evidence, gates, defects, evalRuns, analysis, mcp] = await Promise.all([
      api.get('/contracts/', { project_id: pid }),
      api.get('/evidence/', { project_id: pid }),
      api.get('/gates/', { project_id: pid }),
      api.get('/defects/', { project_id: pid }),
      api.get('/evaluation/runs/', { project_id: pid }),
      api.get('/analysis/', { project_id: pid }),
      api.mcp('tools/list'),
    ])
    data.value = {
      contracts: unwrap(contracts), evidence: unwrap(evidence), gates: unwrap(gates),
      defects: unwrap(defects), evalRuns: unwrap(evalRuns), analysis: analysis || {},
      tools: mcp?.result?.tools || [],
    }
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
  }
}

const stats = computed(() => {
  const ev = data.value.evidence
  const pass = ev.filter((x) => x.verdict === 'pass').length
  const fail = ev.filter((x) => x.verdict === 'fail').length
  const unknown = ev.filter((x) => x.verdict === 'unknown').length
  const total = ev.length
  const latestByContract = new Map()
  ev.forEach((e) => latestByContract.set(e.contract || e.contract_id, e))
  const latest = [...latestByContract.values()]
  const latestPass = latest.filter((x) => x.verdict === 'pass').length
  const evals = data.value.evalRuns
  return {
    contracts: data.value.contracts.length,
    evidenceTotal: total, pass, fail, unknown,
    latestRate: latest.length ? pct(latestPass / latest.length) : '—',
    openDefects: data.value.defects.filter((d) => d.status === 'open' || d.status === 'triaged').length,
    evalPassRate: evals.length ? pct(evals.filter((r) => r.verdict === 'pass').length / evals.length) : '—',
    activeGate: data.value.gates.find((g) => g.is_active) || null,
    flakyCount: data.value.analysis?.flaky?.flaky_contract_ids?.length ?? 0,
  }
})

onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="质量态势总览" desc="需求 → 契约 → 零 LLM 回放 → 证据 → 门禁 → 缺陷 → 评测自循环">
      <template #actions>
        <button class="btn" :disabled="loading" @click="load">{{ loading ? '加载中…' : '刷新' }}</button>
      </template>
    </PageHeader>
    <ErrorBanner :message="error" />

    <div class="grid grid-4">
      <div class="card kpi"><div class="kpi-label">用例契约</div><div class="kpi-value">{{ stats.contracts }}</div><div class="kpi-foot">项目内全部结构化契约</div></div>
      <div class="card kpi"><div class="kpi-label">最新证据通过率</div><div class="kpi-value" style="color:var(--pass)">{{ stats.latestRate }}</div><div class="kpi-foot">每契约仅取最新证据包</div></div>
      <div class="card kpi"><div class="kpi-label">待处理缺陷</div><div class="kpi-value" style="color:var(--fail)">{{ stats.openDefects }}</div><div class="kpi-foot">二次复现确认后自动提单</div></div>
      <div class="card kpi"><div class="kpi-label">AI 应用评测通过率</div><div class="kpi-value" style="color:var(--accent)">{{ stats.evalPassRate }}</div><div class="kpi-foot">共 {{ data.evalRuns.length }} 次评测运行</div></div>
    </div>

    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">三态证据分布</h2><span class="card-sub">共 {{ stats.evidenceTotal }} 个证据包</span></div>
        <div class="pill-bar">
          <div class="pill-pass" :style="{ width: stats.evidenceTotal ? `${stats.pass / stats.evidenceTotal * 100}%` : '0%' }"></div>
          <div class="pill-fail" :style="{ width: stats.evidenceTotal ? `${stats.fail / stats.evidenceTotal * 100}%` : '0%' }"></div>
          <div class="pill-unknown" :style="{ width: stats.evidenceTotal ? `${stats.unknown / stats.evidenceTotal * 100}%` : '0%' }"></div>
        </div>
        <div class="btn-row" style="margin-top:14px">
          <span class="badge badge-pass">通过 {{ stats.pass }}</span>
          <span class="badge badge-fail">失败 {{ stats.fail }}</span>
          <span class="badge badge-unknown">无法判定 {{ stats.unknown }}</span>
          <span class="badge badge-warn">Flaky {{ stats.flakyCount }}</span>
        </div>
        <p class="small muted" style="margin-top:12px">证据不足一律返回 unknown，禁止静默绿灯；flaky 仅在窗口内同契约同时出现 pass 与 fail 时计数。</p>
      </div>
      <div class="card">
        <div class="card-head"><h2 class="card-title">门禁与接入能力</h2><span class="card-sub">{{ data.tools.length }} 个 MCP 工具</span></div>
        <dl class="detail-grid">
          <dt>启用门禁</dt><dd>{{ stats.activeGate ? `${stats.activeGate.name}（${stats.activeGate.gate_type}）` : '未配置' }}</dd>
          <dt>门禁规则</dt><dd class="mono small">{{ stats.activeGate ? JSON.stringify(stats.activeGate.rules) : '—' }}</dd>
          <dt>失败聚类</dt><dd>{{ (data.analysis.clusters || []).length }} 类</dd>
          <dt>回放原则</dt><dd>AI 生成，代码执行；CI 零 LLM</dd>
        </dl>
      </div>
    </div>

    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">最近证据包</h2><router-link to="/evidence" class="small">查看全部 →</router-link></div>
        <div class="table-wrap">
          <table><thead><tr><th>契约编号</th><th>判定</th><th>完整度</th><th>时间</th></tr></thead>
            <tbody>
              <tr v-for="e in data.evidence.slice(-6).reverse()" :key="e.id">
                <td class="mono">{{ e.contract_id }}</td>
                <td><VerdictBadge :verdict="e.verdict" /></td>
                <td>{{ pct(e.completeness) }}</td>
                <td class="small muted nowrap">{{ formatTime(e.created_at) }}</td>
              </tr>
              <tr v-if="!data.evidence.length"><td colspan="4" class="empty">暂无证据包</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h2 class="card-title">失败归因聚类</h2><router-link to="/execution" class="small">执行诊断 →</router-link></div>
        <div class="table-wrap">
          <table><thead><tr><th>类别</th><th>数量</th><th>代表原因</th></tr></thead>
            <tbody>
              <tr v-for="(c, i) in (data.analysis.clusters || [])" :key="i">
                <td><span class="badge badge-info">{{ c.category || c.name || 'unknown' }}</span></td>
                <td>{{ c.count }}</td>
                <td class="small truncate">{{ (c.reasons || []).join('；') || (c.case_ids || []).join(', ') || '—' }}</td>
              </tr>
              <tr v-if="!(data.analysis.clusters || []).length"><td colspan="3" class="empty">暂无失败聚类</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><h2 class="card-title">最近 AI 应用评测</h2><router-link to="/evaluation" class="small">进入评测 →</router-link></div>
      <div class="table-wrap">
        <table><thead><tr><th>#</th><th>类型</th><th>判定</th><th>门禁</th><th>通过率</th><th>安全命中</th><th>LLM 调用</th><th>时间</th></tr></thead>
          <tbody>
            <tr v-for="r in data.evalRuns.slice(-5).reverse()" :key="r.id">
              <td class="mono">{{ r.id }}</td>
              <td>{{ r.kind }}</td>
              <td><VerdictBadge :verdict="r.verdict" /></td>
              <td><VerdictBadge :verdict="r.gate_verdict" /></td>
              <td>{{ pct(r.metrics?.pass_rate) }}</td>
              <td>{{ r.metrics?.security_violations ?? '—' }}</td>
              <td>{{ r.llm_calls }}</td>
              <td class="small muted nowrap">{{ formatTime(r.created_at) }}</td>
            </tr>
            <tr v-if="!data.evalRuns.length"><td colspan="8" class="empty">暂无评测运行</td></tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

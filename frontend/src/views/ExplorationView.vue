<script setup>
import { onMounted, ref } from 'vue'
import { api, unwrap, formatTime, parseJson } from '../api/client'
import { useProject } from '../composables/useProject'
import VerdictBadge from '../components/VerdictBadge.vue'
import PageHeader from '../components/PageHeader.vue'
import ErrorBanner from '../components/ErrorBanner.vue'
import JsonBlock from '../components/JsonBlock.vue'

const { activeProjectId } = useProject()
const contracts = ref([])
const runs = ref([])
const error = ref('')
const busy = ref(false)
const form = ref({ role: 'qa', goal: '', actions: '', contract_ids: '', base_url: '' })
const outcome = ref(null)

async function load() {
  error.value = ''
  try {
    const pid = activeProjectId.value
    if (!pid) { runs.value = []; contracts.value = []; return }
    const [c, r] = await Promise.all([
      api.get('/contracts/', { project_id: pid }),
      api.get('/exploration-runs/', { project_id: pid }),
    ])
    contracts.value = unwrap(c)
    runs.value = unwrap(r).slice().reverse()
  } catch (err) { error.value = err.message }
}

async function submit() {
  error.value = ''
  outcome.value = null
  busy.value = true
  try {
    const body = { project_id: activeProjectId.value, role: form.value.role }
    if (form.value.goal.trim()) body.goal = form.value.goal.trim()
    if (form.value.base_url.trim()) body.base_url = form.value.base_url.trim()
    if (form.value.actions.trim()) body.actions = parseJson(form.value.actions, '探索动作')
    const ids = form.value.contract_ids.split(/[,，\s]+/).map((s) => s.trim()).filter(Boolean)
    if (ids.length) body.contract_ids = ids
    outcome.value = await api.post('/exploration/run/', body)
    await load()
  } catch (err) { error.value = err.message } finally { busy.value = false }
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="探索巡检" desc="角色/业务目标驱动的探索式巡检：草案待审、确定性回放、二次复现确认后自动提单">
      <template #actions><button class="btn" :disabled="busy" @click="load">刷新</button></template>
    </PageHeader>
    <ErrorBanner :message="error" />

    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">发起探索巡检</h2><span class="card-sub">零 LLM · 探索草案不自动执行</span></div>
        <div class="form-row">
          <label class="field"><span>角色</span>
            <select v-model="form.role">
              <option value="qa">qa</option>
              <option value="developer">developer</option>
              <option value="product">product</option>
              <option value="guest">guest</option>
            </select>
          </label>
          <label class="field"><span>base_url（可选）</span>
            <input v-model="form.base_url" type="text" placeholder="http://127.0.0.1:8080" />
          </label>
        </div>
        <label class="field"><span>业务目标 goal（可选，命中需求与契约标题）</span>
          <input v-model="form.goal" type="text" placeholder="例如：订单提交" />
        </label>
        <label class="field"><span>指定契约编号（逗号分隔，与探索动作互斥）</span>
          <input v-model="form.contract_ids" type="text" placeholder="API-001, API-002" />
        </label>
        <label class="field"><span>探索动作 JSON（可选，编译为 status=draft 待审契约）</span>
          <textarea v-model="form.actions" rows="5" placeholder='[{"action":"api_request","method":"GET","path":"/health"}]'></textarea>
        </label>
        <button class="btn btn-primary" :disabled="busy" @click="submit">执行巡检</button>
        <div class="alert alert-info" style="margin-top:12px">
          自动提单仅在连续两次零 LLM 回放均 fail 且归因非环境异常时触发；flaky 与环境异常仅记录不提单。
        </div>

        <div v-if="outcome" style="margin-top:14px">
          <div class="alert alert-info">巡检判定：<VerdictBadge :verdict="outcome.verdict" /> <span class="small muted">TaskRun #{{ outcome.task_run_id }} · LLM 调用 {{ outcome.llm_calls ?? 0 }}</span></div>
          <div v-if="outcome.compiled_contracts?.length" class="alert alert-info">待审草案：<span v-for="c in outcome.compiled_contracts" :key="c" class="mono">{{ c }} </span>（需人工审阅后才可执行）</div>
          <div class="card-title" style="margin:10px 0 6px">回放明细</div>
          <div class="table-wrap">
            <table><thead><tr><th>契约编号</th><th>判定</th><th>归因 / 缺陷</th></tr></thead>
              <tbody>
                <tr v-for="(r, i) in (outcome.replays || [])" :key="i">
                  <td class="mono">{{ r.contract_id }}</td>
                  <td><VerdictBadge :verdict="r.verdict" /></td>
                  <td class="small">{{ r.category || (r.defect_id ? `缺陷 #${r.defect_id}` : '') || (r.reasons || []).join('；') }}</td>
                </tr>
                <tr v-if="!(outcome.replays || []).length"><td colspan="3" class="empty">无回放记录</td></tr>
              </tbody>
            </table>
          </div>
          <div v-if="outcome.reasons?.length" class="card-title" style="margin:12px 0 6px">巡检说明</div>
          <ul v-if="outcome.reasons?.length" class="small" style="padding-left:18px;margin:0 0 12px">
            <li v-for="(r, i) in outcome.reasons" :key="i">{{ r }}</li>
          </ul>
          <div class="card-title" style="margin-bottom:6px">完整结果</div>
          <JsonBlock :value="outcome" />
        </div>
      </div>

      <div class="card">
        <div class="card-head"><h2 class="card-title">巡检历史</h2><span class="card-sub">{{ runs.length }} 条</span></div>
        <div class="table-wrap">
          <table><thead><tr><th>#</th><th>角色 / 目标</th><th>判定</th><th>契约</th><th>缺陷</th><th>时间</th></tr></thead>
            <tbody>
              <tr v-for="r in runs" :key="r.id">
                <td class="mono">{{ r.id }}</td>
                <td>{{ r.role }} <span class="muted small">{{ r.goal }}</span></td>
                <td><VerdictBadge :verdict="r.verdict" /></td>
                <td class="mono small">{{ (r.contracts || []).length }}</td>
                <td class="mono small">{{ (r.defects || []).join(', ') || '—' }}</td>
                <td class="small muted nowrap">{{ formatTime(r.created_at) }}</td>
              </tr>
              <tr v-if="!runs.length"><td colspan="6" class="empty">暂无巡检记录</td></tr>
            </tbody>
          </table>
        </div>
        <div class="card-title" style="margin:16px 0 8px">项目契约编号参考</div>
        <div class="btn-row">
          <span v-for="c in contracts" :key="c.id" class="badge badge-info mono">{{ c.contract_id }}</span>
          <span v-if="!contracts.length" class="muted small">暂无契约</span>
        </div>
      </div>
    </div>
  </div>
</template>

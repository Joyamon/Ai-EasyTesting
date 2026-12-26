<script setup>
import { onMounted, ref, computed } from 'vue'
import { api, unwrap, formatTime } from '../api/client'
import { useProject } from '../composables/useProject'
import VerdictBadge from '../components/VerdictBadge.vue'
import PageHeader from '../components/PageHeader.vue'
import ErrorBanner from '../components/ErrorBanner.vue'
import JsonBlock from '../components/JsonBlock.vue'

const { activeProjectId } = useProject()
const items = ref([])
const filter = ref({ status: '', priority: '' })
const error = ref('')
const notice = ref('')
const yamlText = ref('')
const showImport = ref(false)
const selected = ref(null)
const yamlView = ref('')
const replayResult = ref(null)
const baseUrl = ref('')
const busy = ref(false)

const filtered = computed(() => items.value.filter((c) =>
  (!filter.value.status || c.status === filter.value.status) &&
  (!filter.value.priority || c.priority === filter.value.priority)))

async function load() {
  error.value = ''
  try { items.value = unwrap(await api.get('/contracts/', { project_id: activeProjectId.value })) }
  catch (err) { error.value = err.message }
}

async function importYaml() {
  error.value = ''; notice.value = ''
  try {
    const res = await api.post('/contracts/import_yaml/', {
      project_id: activeProjectId.value, yaml_text: yamlText.value,
    })
    notice.value = `契约 ${res.contract_id} 已导入（状态：${res.status}）`
    showImport.value = false
    yamlText.value = ''
    await load()
  } catch (err) { error.value = err.message }
}

async function viewYaml(c) {
  error.value = ''; replayResult.value = null
  selected.value = c
  try {
    const res = await api.get(`/contracts/${c.id}/export_yaml/`)
    yamlView.value = res.yaml || ''
  } catch (err) { error.value = err.message }
}

async function replay(c) {
  error.value = ''; notice.value = ''; busy.value = true; replayResult.value = null
  try {
    replayResult.value = await api.post(`/contracts/${c.id}/replay/`, { base_url: baseUrl.value })
    selected.value = c
    await load()
  } catch (err) { error.value = err.message } finally { busy.value = false }
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="用例契约" desc="ai-easytesting/v1 结构化契约：可导入导出、入 Git 评审、需求追溯">
      <template #actions>
        <select v-model="filter.status" style="width:130px"><option value="">全部状态</option><option value="draft">draft</option><option value="reviewed">reviewed</option><option value="active">active</option></select>
        <select v-model="filter.priority" style="width:110px"><option value="">全部优先级</option><option value="P0">P0</option><option value="P1">P1</option><option value="P2">P2</option><option value="P3">P3</option></select>
        <button class="btn btn-primary" @click="showImport = !showImport">导入 YAML</button>
        <button class="btn" @click="load">刷新</button>
      </template>
    </PageHeader>
    <ErrorBanner :message="error" />
    <div v-if="notice" class="alert alert-ok">{{ notice }}</div>

    <div v-if="showImport" class="card">
      <div class="card-head"><h2 class="card-title">导入契约 YAML</h2></div>
      <label class="field"><span>契约文本（schemaVersion / id / title / steps）</span><textarea v-model="yamlText" style="min-height:220px" placeholder="schemaVersion: ai-easytesting/v1&#10;id: API-ORDER-201&#10;title: 创建订单成功&#10;steps: [...]"></textarea></label>
      <div class="btn-row">
        <button class="btn btn-primary" @click="importYaml">导入</button>
        <button class="btn" @click="showImport = false">取消</button>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><h2 class="card-title">契约列表</h2><span class="card-sub">{{ filtered.length }} / {{ items.length }}</span></div>
      <div class="table-wrap">
        <table><thead><tr><th>契约编号</th><th>标题</th><th>状态</th><th>优先级</th><th>来源</th><th>追溯</th><th>更新时间</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="c in filtered" :key="c.id">
              <td class="mono"><strong>{{ c.contract_id }}</strong></td>
              <td>{{ c.title }}</td>
              <td><span class="badge" :class="`badge-${c.status}`">{{ c.status }}</span></td>
              <td><span class="badge badge-info">{{ c.priority }}</span></td>
              <td class="small muted">{{ c.source }}</td>
              <td class="small muted">{{ c.traceability?.requirement_id ? `#${c.traceability.requirement_id}` : '—' }}</td>
              <td class="small muted nowrap">{{ formatTime(c.updated_at) }}</td>
              <td class="nowrap">
                <button class="btn btn-sm" @click="viewYaml(c)">查看 / 回放</button>
                <button class="btn btn-sm btn-primary" :disabled="busy" @click="replay(c)">回放</button>
              </td>
            </tr>
            <tr v-if="!filtered.length"><td colspan="8" class="empty">暂无契约</td></tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-if="selected" class="card">
      <div class="card-head">
        <h2 class="card-title">{{ selected.contract_id }} · {{ selected.title }}</h2>
        <button class="btn btn-sm" @click="selected = null">关闭</button>
      </div>
      <div class="form-row" style="align-items:end;margin-bottom:14px">
        <label class="field" style="margin:0"><span>回放 base_url（UI 契约必填；留空走离线快照）</span><input v-model="baseUrl" type="text" placeholder="http://127.0.0.1:8001 或 file:///..." /></label>
        <button class="btn btn-primary" :disabled="busy" @click="replay(selected)">{{ busy ? '回放中…' : '执行零 LLM 回放' }}</button>
      </div>
      <div v-if="replayResult" class="alert alert-info">
        回放判定：<VerdictBadge :verdict="replayResult.verdict" />
        <span class="small"> 任务 #{{ replayResult.task_run_id }} · LLM 调用 {{ replayResult.llm_calls ?? 0 }} 次</span>
        <div v-if="replayResult.reasons?.length" class="small" style="margin-top:6px">{{ replayResult.reasons.join('；') }}</div>
      </div>
      <div class="card-title" style="margin-bottom:8px">YAML 契约</div>
      <JsonBlock :value="yamlView" dark />
    </div>
  </div>
</template>

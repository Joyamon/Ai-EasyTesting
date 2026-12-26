<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { api, parseJson } from '../api/client'
import { useProject } from '../composables/useProject'
import PageHeader from '../components/PageHeader.vue'
import ErrorBanner from '../components/ErrorBanner.vue'
import JsonBlock from '../components/JsonBlock.vue'

const { activeProjectId } = useProject()
const tools = ref([])
const selected = ref('')
const argsText = ref('{}')
const response = ref(null)
const error = ref('')
const busy = ref(false)
const filter = ref('')

const visibleTools = computed(() => {
  const q = filter.value.trim().toLowerCase()
  return q ? tools.value.filter((t) => t.name.toLowerCase().includes(q) || (t.description || '').toLowerCase().includes(q)) : tools.value
})

const currentTool = computed(() => tools.value.find((t) => t.name === selected.value) || null)

function defaultArgs(tool) {
  const props = tool?.inputSchema?.properties || {}
  const required = tool?.inputSchema?.required || []
  const out = {}
  Object.keys(props).forEach((key) => {
    if (!required.includes(key) && key !== 'project_id') return
    const type = props[key].type
    if (key === 'project_id') out[key] = activeProjectId.value
    else if (type === 'integer') out[key] = 0
    else if (type === 'number') out[key] = 0
    else if (type === 'boolean') out[key] = false
    else if (type === 'array') out[key] = []
    else if (type === 'object') out[key] = {}
    else out[key] = ''
  })
  return out
}

function selectTool(name) {
  selected.value = name
  argsText.value = JSON.stringify(defaultArgs(tools.value.find((t) => t.name === name)), null, 2)
  response.value = null
  error.value = ''
}

async function load() {
  error.value = ''
  try {
    const res = await api.mcp('tools/list')
    if (res?.error) throw new Error(res.error.message || '工具目录加载失败')
    tools.value = res?.result?.tools || []
    if (!tools.value.some((t) => t.name === selected.value)) {
      selectTool(tools.value[0]?.name || '')
    }
  } catch (err) { error.value = err.message }
}

async function call() {
  error.value = ''; response.value = null; busy.value = true
  try {
    const args = parseJson(argsText.value, '工具参数')
    // 工具参数可编辑，但项目作用域始终由全局项目选择器锁定，避免跨项目调用。
    if (currentTool.value?.inputSchema?.properties?.project_id) {
      args.project_id = activeProjectId.value
      argsText.value = JSON.stringify(args, null, 2)
    }
    response.value = await api.mcp('tools/call', { name: selected.value, arguments: args })
  } catch (err) { error.value = err.message } finally { busy.value = false }
}

const hasRpcError = computed(() => Boolean(response.value?.error || response.value?.result?.isError))

watch(() => activeProjectId.value, () => {
  if (selected.value) argsText.value = JSON.stringify(defaultArgs(currentTool.value), null, 2)
})
onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="MCP 工具浏览器" desc="JSON-RPC 2.0 工具目录与在线调用；与编码 Agent 共用同一 18 个服务端工具">
      <template #actions><button class="btn" :disabled="busy" @click="load">刷新工具目录</button></template>
    </PageHeader>
    <ErrorBanner :message="error" />

    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">工具目录</h2><span class="card-sub">{{ tools.length }} 个工具</span></div>
        <label class="field"><span>搜索</span><input v-model="filter" type="text" placeholder="按名称或描述过滤" /></label>
        <div class="table-wrap" style="max-height:560px;overflow-y:auto">
          <table><thead><tr><th>工具名称</th><th>描述</th><th>必填参数</th></tr></thead>
            <tbody>
              <tr v-for="t in visibleTools" :key="t.name" style="cursor:pointer" :style="selected === t.name ? 'background:var(--accent-soft)' : ''" @click="selectTool(t.name)">
                <td class="mono" style="font-weight:600">{{ t.name }}</td>
                <td class="small">{{ t.description }}</td>
                <td class="mono small muted">{{ (t.inputSchema?.required || []).join(', ') || '—' }}</td>
              </tr>
              <tr v-if="!visibleTools.length"><td colspan="3" class="empty">未匹配到工具</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-head"><h2 class="card-title">调用工具</h2><span class="card-sub mono">{{ selected || '未选择' }}</span></div>
        <div v-if="currentTool" class="alert alert-info">{{ currentTool.description }}</div>
        <div v-if="currentTool" class="card-title" style="margin-bottom:6px">输入 Schema</div>
        <JsonBlock v-if="currentTool" :value="currentTool.inputSchema" />
        <label class="field" style="margin-top:14px"><span>arguments JSON</span>
          <textarea v-model="argsText" rows="9"></textarea>
        </label>
        <button class="btn btn-primary" :disabled="busy || !selected || !activeProjectId" @click="call">执行 tools/call</button>
        <div v-if="!activeProjectId" class="small muted" style="margin-top:8px">请先选择项目后再调用工具</div>
        <div v-if="response" style="margin-top:16px">
          <div class="card-head">
            <div class="card-title">JSON-RPC 响应</div>
            <span class="badge" :class="hasRpcError ? 'badge-fail' : 'badge-pass'">
              {{ response.error ? `RPC 错误 ${response.error.code}` : (response.result?.isError ? 'isError: true' : 'OK') }}
            </span>
          </div>
          <div v-if="response.error" class="alert alert-error">{{ response.error.message }}</div>
          <JsonBlock :value="response" />
        </div>
      </div>
    </div>
  </div>
</template>

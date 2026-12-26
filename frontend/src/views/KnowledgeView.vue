<script setup>
import { onMounted, ref } from 'vue'
import { api, unwrap, formatTime } from '../api/client'
import { useProject } from '../composables/useProject'
import PageHeader from '../components/PageHeader.vue'
import ErrorBanner from '../components/ErrorBanner.vue'

const { activeProjectId } = useProject()
const docs = ref([])
const hits = ref(null)
const query = ref('')
const form = ref({ title: '', content: '', source_type: 'manual' })
const error = ref('')
const notice = ref('')

async function load() {
  error.value = ''
  try { docs.value = unwrap(await api.get('/knowledge/', { project_id: activeProjectId.value })) }
  catch (err) { error.value = err.message }
}

async function ingest() {
  error.value = ''; notice.value = ''
  try {
    if (!form.value.content.trim()) throw new Error('知识内容不能为空')
    const res = await api.post('/knowledge/ingest/', {
      project_id: activeProjectId.value,
      title: form.value.title || '未命名知识文档',
      content: form.value.content,
      source_type: form.value.source_type,
    })
    notice.value = `已入库并切分为 ${res.chunks} 个知识块`
    form.value = { title: '', content: '', source_type: 'manual' }
    await load()
  } catch (err) { error.value = err.message }
}

async function search() {
  error.value = ''
  try {
    const res = await api.get('/knowledge/search/', { project_id: activeProjectId.value, q: query.value })
    hits.value = res.hits || []
  } catch (err) { error.value = err.message }
}

async function remove(id) {
  if (!confirm('确定删除该知识文档？')) return
  try { await api.del(`/knowledge/${id}/`); await load() } catch (err) { error.value = err.message }
}
onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="知识库" desc="本地 RAG 混合检索：文档解析、分块、哈希向量与关键词重叠召回">
      <template #actions><button class="btn" @click="load">刷新</button></template>
    </PageHeader>
    <ErrorBanner :message="error" />
    <div v-if="notice" class="alert alert-ok">{{ notice }}</div>

    <div class="card">
      <div class="card-head"><h2 class="card-title">混合检索</h2><span class="card-sub">召回上下文供 Generator 与评测使用</span></div>
      <div class="form-row" style="align-items:end">
        <label class="field" style="margin:0"><span>查询词</span><input v-model="query" type="text" placeholder="例如：如何提交订单" @keyup.enter="search" /></label>
        <button class="btn btn-primary" @click="search">检索</button>
      </div>
      <div v-if="hits !== null" style="margin-top:14px">
        <div v-if="!hits.length" class="empty">未命中知识块</div>
        <div v-for="(h, i) in hits" :key="i" class="alert alert-info" style="margin-bottom:8px">
          <strong>{{ h.title }}</strong> <span class="small">（相关度 {{ h.score?.toFixed?.(3) ?? h.score }}）</span>
          <div class="small" style="margin-top:6px">{{ h.text }}</div>
        </div>
      </div>
    </div>

    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">知识文档</h2><span class="card-sub">{{ docs.length }} 篇</span></div>
        <div class="table-wrap">
          <table><thead><tr><th>#</th><th>标题</th><th>类型</th><th>时间</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="d in docs" :key="d.id">
                <td class="mono">{{ d.id }}</td>
                <td><strong>{{ d.title }}</strong></td>
                <td><span class="badge badge-info">{{ d.source_type }}</span></td>
                <td class="small muted nowrap">{{ formatTime(d.created_at) }}</td>
                <td><button class="btn btn-sm btn-danger" @click="remove(d.id)">删除</button></td>
              </tr>
              <tr v-if="!docs.length"><td colspan="5" class="empty">暂无知识文档</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h2 class="card-title">录入知识</h2></div>
        <label class="field"><span>标题</span><input v-model="form.title" type="text" placeholder="例如：订单提交业务规则" /></label>
        <label class="field"><span>来源类型</span>
          <select v-model="form.source_type"><option value="manual">手工</option><option value="prd">PRD</option><option value="api_doc">接口文档</option><option value="faq">FAQ</option></select>
        </label>
        <label class="field"><span>正文</span><textarea v-model="form.content" placeholder="输入业务规则、接口说明或 FAQ 内容"></textarea></label>
        <button class="btn btn-primary" @click="ingest">入库并向量化</button>
      </div>
    </div>
  </div>
</template>

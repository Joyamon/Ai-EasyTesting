<script setup>
import { onMounted, ref } from 'vue'
import { api, unwrap, formatTime } from '../api/client'
import { useProject } from '../composables/useProject'
import PageHeader from '../components/PageHeader.vue'
import ErrorBanner from '../components/ErrorBanner.vue'

const { activeProjectId } = useProject()
const items = ref([])
const error = ref('')
const notice = ref('')
const form = ref({ title: '', content: '', source: 'prd' })

async function load() {
  error.value = ''
  try { items.value = unwrap(await api.get('/requirements/', { project_id: activeProjectId.value })) }
  catch (err) { error.value = err.message }
}

async function save() {
  error.value = ''; notice.value = ''
  try {
    if (!form.value.title.trim()) throw new Error('需求标题不能为空')
    await api.post('/requirements/', { ...form.value, project: activeProjectId.value })
    notice.value = '需求已录入，可用于驱动契约生成'
    form.value = { title: '', content: '', source: 'prd' }
    await load()
  } catch (err) { error.value = err.message }
}

async function remove(id) {
  if (!confirm('确定删除该需求？')) return
  try { await api.del(`/requirements/${id}/`); await load() } catch (err) { error.value = err.message }
}
onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="需求管理" desc="需求是知识检索、契约生成与需求追溯的起点">
      <template #actions><button class="btn" @click="load">刷新</button></template>
    </PageHeader>
    <ErrorBanner :message="error" />
    <div v-if="notice" class="alert alert-ok">{{ notice }}</div>

    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">需求列表</h2><span class="card-sub">{{ items.length }} 条</span></div>
        <div class="table-wrap">
          <table><thead><tr><th>#</th><th>标题</th><th>来源</th><th>内容</th><th>时间</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="r in items" :key="r.id">
                <td class="mono">{{ r.id }}</td>
                <td><strong>{{ r.title }}</strong></td>
                <td><span class="badge badge-info">{{ r.source }}</span></td>
                <td class="small truncate">{{ r.content }}</td>
                <td class="small muted nowrap">{{ formatTime(r.created_at) }}</td>
                <td><button class="btn btn-sm btn-danger" @click="remove(r.id)">删除</button></td>
              </tr>
              <tr v-if="!items.length"><td colspan="6" class="empty">暂无需求</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h2 class="card-title">录入需求</h2></div>
        <label class="field"><span>标题</span><input v-model="form.title" type="text" placeholder="例如：创建订单接口返回 201" /></label>
        <label class="field"><span>来源</span>
          <select v-model="form.source"><option value="prd">PRD</option><option value="issue">缺陷/工单</option><option value="manual">手工录入</option></select>
        </label>
        <label class="field"><span>需求内容</span><textarea v-model="form.content" placeholder="描述业务规则、接口契约与异常分支"></textarea></label>
        <button class="btn btn-primary" @click="save">保存需求</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { api, unwrap, formatTime } from '../api/client'
import { useProject } from '../composables/useProject'
import PageHeader from '../components/PageHeader.vue'
import ErrorBanner from '../components/ErrorBanner.vue'

const { projects, refreshProjects, setProject } = useProject()
const error = ref('')
const notice = ref('')
const form = ref({ id: null, name: '', description: '' })

async function load() { error.value = ''; await refreshProjects() }

async function save() {
  error.value = ''
  notice.value = ''
  try {
    const payload = { name: form.value.name.trim(), description: form.value.description }
    if (!payload.name) throw new Error('项目名称不能为空')
    if (form.value.id) await api.put(`/projects/${form.value.id}/`, payload)
    else await api.post('/projects/', payload)
    notice.value = form.value.id ? '项目已更新' : '项目已创建'
    form.value = { id: null, name: '', description: '' }
    await load()
  } catch (err) { error.value = err.message }
}

function edit(p) { form.value = { id: p.id, name: p.name, description: p.description || '' } }
async function remove(p) {
  if (!confirm(`确定删除项目「${p.name}」？其下契约、证据与缺陷会级联删除。`)) return
  try { await api.del(`/projects/${p.id}/`); await load() } catch (err) { error.value = err.message }
}
onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="项目管理" desc="平台顶层作用域；切换项目会同步刷新所有页面数据">
      <template #actions><button class="btn" @click="load">刷新</button></template>
    </PageHeader>
    <ErrorBanner :message="error" />
    <div v-if="notice" class="alert alert-ok">{{ notice }}</div>

    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">项目列表</h2><span class="card-sub">{{ projects.length }} 个</span></div>
        <div class="table-wrap">
          <table><thead><tr><th>#</th><th>名称</th><th>说明</th><th>创建时间</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="p in projects" :key="p.id">
                <td class="mono">{{ p.id }}</td>
                <td><strong>{{ p.name }}</strong></td>
                <td class="small muted">{{ p.description || '—' }}</td>
                <td class="small muted nowrap">{{ formatTime(p.created_at) }}</td>
                <td class="nowrap">
                  <button class="btn btn-sm" @click="setProject(p.id)">切换</button>
                  <button class="btn btn-sm" @click="edit(p)">编辑</button>
                  <button class="btn btn-sm btn-danger" @click="remove(p)">删除</button>
                </td>
              </tr>
              <tr v-if="!projects.length"><td colspan="5" class="empty">暂无项目</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h2 class="card-title">{{ form.id ? '编辑项目' : '新建项目' }}</h2></div>
        <label class="field"><span>项目名称</span><input v-model="form.name" type="text" placeholder="例如：电商订单服务" /></label>
        <label class="field"><span>说明</span><textarea v-model="form.description" placeholder="项目范围与业务背景"></textarea></label>
        <div class="btn-row">
          <button class="btn btn-primary" @click="save">保存</button>
          <button v-if="form.id" class="btn" @click="form = { id: null, name: '', description: '' }">取消</button>
        </div>
      </div>
    </div>
  </div>
</template>

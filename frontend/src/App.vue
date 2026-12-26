<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { navGroups } from './router'
import { useProject } from './composables/useProject'

const route = useRoute()
const { projects, activeProjectId, error: projectError, refreshProjects, setProject } = useProject()
const healthy = ref(false)

async function checkHealth() {
  try {
    const data = await fetch('/health/').then((r) => r.json())
    healthy.value = data.status === 'ok'
  } catch {
    healthy.value = false
  }
}

onMounted(async () => {
  await refreshProjects()
  checkHealth()
})
</script>

<template>
  <div class="layout">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-mark">AI</div>
        <div>
          <div class="brand-title">AI 测试平台</div>
          <div class="brand-sub">Quality Console</div>
        </div>
      </div>
      <div v-for="group in navGroups" :key="group.label">
        <div class="nav-group">{{ group.label }}</div>
        <router-link v-for="item in group.items" :key="item.path" :to="item.path" class="nav-link">
          <span class="nav-icon">{{ item.icon }}</span>
          <span class="nav-text">{{ item.title }}</span>
        </router-link>
      </div>
      <div class="sidebar-foot">契约化用例 · 零 LLM 回放<br />三态判定 · 证据优先</div>
    </aside>

    <div class="main">
      <header class="topbar">
        <div class="topbar-title">{{ route.meta.title }}</div>
        <div class="topbar-right">
          <span class="small muted"><span class="health-dot" :class="{ bad: !healthy }"></span>{{ healthy ? '后端在线' : '后端离线' }}</span>
          <select v-model.number="activeProjectId" class="project-select" aria-label="选择项目" @change="setProject(activeProjectId)">
            <option v-for="p in projects" :key="p.id" :value="p.id">{{ p.name }}</option>
            <option v-if="!projects.length" :value="0">无项目</option>
          </select>
        </div>
      </header>
      <main class="content">
        <div v-if="projectError" class="alert alert-error">项目加载失败：{{ projectError }}</div>
        <router-view :key="`${route.path}-${activeProjectId}`" />
      </main>
    </div>
  </div>
</template>

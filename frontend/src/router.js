import { createRouter, createWebHashHistory } from 'vue-router'

import DashboardView from './views/DashboardView.vue'
import ProjectsView from './views/ProjectsView.vue'
import RequirementsView from './views/RequirementsView.vue'
import KnowledgeView from './views/KnowledgeView.vue'
import ContractsView from './views/ContractsView.vue'
import EvidenceView from './views/EvidenceView.vue'
import GatesView from './views/GatesView.vue'
import ExecutionView from './views/ExecutionView.vue'
import ExplorationView from './views/ExplorationView.vue'
import DefectsView from './views/DefectsView.vue'
import EvaluationView from './views/EvaluationView.vue'
import McpView from './views/McpView.vue'

export const navGroups = [
  {
    label: '质量态势',
    items: [
      { path: '/', title: '总览仪表盘', icon: '◈' },
      { path: '/execution', title: '执行与诊断', icon: '▶' },
    ],
  },
  {
    label: '资产与执行',
    items: [
      { path: '/projects', title: '项目管理', icon: '▣' },
      { path: '/requirements', title: '需求管理', icon: '☰' },
      { path: '/knowledge', title: '知识库', icon: '❖' },
      { path: '/contracts', title: '用例契约', icon: '⌘' },
      { path: '/evidence', title: '证据包', icon: '▤' },
      { path: '/gates', title: '质量门禁', icon: '⛨' },
    ],
  },
  {
    label: '闭环与开放',
    items: [
      { path: '/exploration', title: '探索巡检', icon: '✦' },
      { path: '/defects', title: '缺陷与变更验证', icon: '⚑' },
      { path: '/evaluation', title: 'AI 应用评测', icon: '◎' },
      { path: '/mcp', title: 'MCP 工具', icon: '⚙' },
    ],
  },
]

const routes = navGroups.flatMap((g) => g.items).map((item) => ({
  path: item.path,
  component: {
    '/': DashboardView,
    '/execution': ExecutionView,
    '/projects': ProjectsView,
    '/requirements': RequirementsView,
    '/knowledge': KnowledgeView,
    '/contracts': ContractsView,
    '/evidence': EvidenceView,
    '/gates': GatesView,
    '/exploration': ExplorationView,
    '/defects': DefectsView,
    '/evaluation': EvaluationView,
    '/mcp': McpView,
  }[item.path],
  meta: { title: item.title },
}))

export const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

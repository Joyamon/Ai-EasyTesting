import { ref, computed } from 'vue'
import { api, unwrap } from '../api/client'

const projects = ref([])
const activeProjectId = ref(Number(localStorage.getItem('aiqa_project_id')) || 0)
const error = ref('')
const loaded = ref(false)

export function useProject() {
  const activeProject = computed(() => projects.value.find((p) => p.id === activeProjectId.value) || null)

  async function refreshProjects() {
    try {
      error.value = ''
      projects.value = unwrap(await api.get('/projects/'))
      loaded.value = true
      if (!projects.value.some((p) => p.id === activeProjectId.value)) {
        activeProjectId.value = projects.value[0]?.id || 0
      }
    } catch (err) {
      error.value = err.message
    }
  }

  function setProject(id) {
    activeProjectId.value = Number(id)
    localStorage.setItem('aiqa_project_id', String(activeProjectId.value))
  }

  return { projects, activeProjectId, activeProject, error, loaded, refreshProjects, setProject }
}

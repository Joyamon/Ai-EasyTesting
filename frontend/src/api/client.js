const BASE = '/api/v1'

function errorMessage(payload, status) {
  if (typeof payload === 'string') return payload
  if (Array.isArray(payload)) return payload.map((x) => errorMessage(x, status)).join('；')
  if (payload && typeof payload === 'object') {
    if (payload.error) return String(payload.error)
    if (payload.detail) return String(payload.detail)
    const parts = Object.entries(payload).map(([k, v]) => `${k}: ${errorMessage(v, status)}`)
    if (parts.length) return parts.join('；')
  }
  return `请求失败（HTTP ${status}）`
}

export async function request(path, options = {}) {
  const { method = 'GET', body, params } = options
  let url = `${BASE}${path}`
  if (params && Object.keys(params).length) {
    const qs = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v))
    })
    if (qs.toString()) url += `?${qs.toString()}`
  }
  const init = { method, headers: { Accept: 'application/json' } }
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method.toUpperCase())) {
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/)
    if (match) init.headers['X-CSRFToken'] = decodeURIComponent(match[1])
  }
  if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json'
    init.body = typeof body === 'string' ? body : JSON.stringify(body)
  }
  let res
  try {
    res = await fetch(url, init)
  } catch (err) {
    throw new Error(`无法连接后端服务：${err.message}`)
  }
  const text = await res.text()
  let data = null
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = text
    }
  }
  if (!res.ok) throw new Error(errorMessage(data, res.status))
  return data
}

export function unwrap(data) {
  if (Array.isArray(data)) return data
  if (data && Array.isArray(data.results)) return data.results
  return []
}

export const api = {
  get: (path, params) => request(path, { method: 'GET', params }),
  post: (path, body, params) => request(path, { method: 'POST', body, params }),
  put: (path, body) => request(path, { method: 'PUT', body }),
  patch: (path, body) => request(path, { method: 'PATCH', body }),
  del: (path) => request(path, { method: 'DELETE' }),
  mcp: (method, params = {}) => request('/mcp/', { method: 'POST', body: { jsonrpc: '2.0', id: Date.now(), method, params } }),
}

export function parseJson(text, label = 'JSON') {
  try {
    return JSON.parse(text || '{}')
  } catch (err) {
    throw new Error(`${label} 格式非法：${err.message}`)
  }
}

export function formatTime(value) {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return String(value)
  return d.toLocaleString('zh-CN', { hour12: false })
}

export function pct(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—'
  return `${(Number(value) * 100).toFixed(1)}%`
}

export function getStoredToken(): string {
  const params = new URLSearchParams(window.location.search)
  const fromUrl = params.get('k')?.trim()
  if (fromUrl) {
    try {
      localStorage.setItem('shijuan-token', fromUrl)
    } catch {
      // ignore storage failure
    }
    // 读完立即从地址栏剥离 ?k=，避免无效令牌覆盖重填或泄露到历史记录/Referer
    try {
      params.delete('k')
      const qs = params.toString()
      const cleanUrl = `${window.location.pathname}${qs ? `?${qs}` : ''}${window.location.hash}`
      window.history.replaceState(null, '', cleanUrl)
    } catch {
      // ignore history failure
    }
    return fromUrl
  }
  try {
    return localStorage.getItem('shijuan-token') || ''
  } catch {
    return ''
  }
}

export function setStoredToken(token: string) {
  try {
    if (token) localStorage.setItem('shijuan-token', token.trim())
    else localStorage.removeItem('shijuan-token')
  } catch {
    // ignore
  }
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function apiFetch<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken()
  const headers = new Headers(init.headers || {})
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const resp = await fetch(path, { ...init, headers })
  if (!resp.ok) {
    let detail = resp.statusText
    try {
      const data = await resp.json()
      if (data?.detail) detail = String(data.detail)
    } catch {
      // ignore
    }
    throw new ApiError(resp.status, detail)
  }
  const ct = resp.headers.get('content-type') || ''
  if (ct.includes('application/json')) {
    return (await resp.json()) as T
  }
  return (await resp.text()) as unknown as T
}

export function buildAuthedUrl(path: string): string {
  const token = getStoredToken()
  const sep = path.includes('?') ? '&' : '?'
  return token ? `${path}${sep}k=${encodeURIComponent(token)}` : path
}

export interface DesktopBridge {
  pick_folder?: (initialDir?: string) => Promise<string> | string
  open_in_explorer?: (targetPath?: string) => Promise<{ ok?: boolean; path?: string; error?: string }> | { ok?: boolean; path?: string; error?: string }
  get_runtime_info?: () => Promise<Record<string, any>> | Record<string, any>
  resolve_close?: (action: 'tray' | 'exit' | 'cancel', remember?: boolean) => Promise<{ ok?: boolean; action?: string; error?: string }> | { ok?: boolean; action?: string; error?: string }
  hide_to_tray?: () => Promise<{ ok?: boolean; error?: string }> | { ok?: boolean; error?: string }
}

export async function resolveWindowClose(
  action: 'tray' | 'exit' | 'cancel',
  remember = false,
): Promise<{ ok?: boolean; action?: string; error?: string }> {
  const bridge = window.pywebview?.api
  if (bridge && typeof bridge.resolve_close === 'function') {
    try {
      const res = await bridge.resolve_close(action, remember)
      if (res && typeof res === 'object') return res
    } catch {
      // fall back to loopback FastAPI endpoint
    }
  }
  return await apiFetch('/api/v1/admin/local/window-close-resolve', {
    method: 'POST',
    body: JSON.stringify({ action, remember }),
  })
}

declare global {
  interface Window {
    pywebview?: {
      api?: DesktopBridge
    }
  }
}

export async function pickLocalFolder(initialDir = ''): Promise<string> {
  const bridge = window.pywebview?.api
  if (bridge && typeof bridge.pick_folder === 'function') {
    try {
      const picked = await bridge.pick_folder(initialDir)
      if (typeof picked === 'string') return picked.trim()
    } catch {
      // fall back to local FastAPI endpoint
    }
  }
  const res = await apiFetch('/api/v1/admin/local/pick-folder', {
    method: 'POST',
    body: JSON.stringify({ initial_dir: initialDir }),
  })
  if (res?.ok === false && res?.error) {
    throw new Error(String(res.error))
  }
  return String(res?.path || '').trim()
}

export async function openLocalFolder(opts: {
  taskId?: string
  bookId?: string
  path?: string
}): Promise<{ ok: boolean; path?: string; selected_file?: boolean }> {
  try {
    return await apiFetch('/api/v1/admin/local/open-folder', {
      method: 'POST',
      body: JSON.stringify({
        task_id: opts.taskId || '',
        book_id: opts.bookId || '',
        path: opts.path || '',
      }),
    })
  } catch (err) {
    const bridge = window.pywebview?.api
    if (opts.path && bridge && typeof bridge.open_in_explorer === 'function') {
      const res = await bridge.open_in_explorer(opts.path)
      if (res?.ok) return { ok: true, path: res.path }
    }
    throw err
  }
}

export interface TaskSnapshot {
  id: string
  url: string
  标题: string
  状态: string
  进度: [number, number]
  错误: string
  输出文件: string
  输出目录?: string
  耗时秒: number
  增量跳过: number
  品类: string
}

export interface BookItem {
  id: string
  标题: string
  文件?: string
  大小?: number
  修改时间?: number
  品类?: string
  章节数?: number
  话数?: number
  页数?: number
  可追更?: boolean
  分组?: string
  目录名?: string
  来源域?: string
}

export interface PurifyRule {
  id: string
  名称: string
  分组: string
  模式: string
  替换: string
  是正则: boolean
  启用: boolean
  作用域: string
  应用到标题: boolean
  优先级: number
}

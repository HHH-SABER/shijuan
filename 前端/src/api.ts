export function getStoredToken(): string {
  const params = new URLSearchParams(window.location.search)
  const fromUrl = params.get('k')?.trim()
  if (fromUrl) {
    try {
      localStorage.setItem('shijuan-token', fromUrl)
    } catch {
      // ignore storage failure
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

export interface TaskSnapshot {
  id: string
  url: string
  标题: string
  状态: string
  进度: [number, number]
  错误: string
  输出文件: string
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

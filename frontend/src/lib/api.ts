
const configuredApiUrl = process.env.NEXT_PUBLIC_API_URL?.replace(/\/+$/, '')
const API_URL = configuredApiUrl
  ? configuredApiUrl.endsWith('/api/v1')
    ? configuredApiUrl
    : `${configuredApiUrl}/api/v1`
  : 'http://127.0.0.1:8000/api/v1'

const TOKEN_KEY = 'agentflow_access_token'

export function saveToken(token: string) {
  sessionStorage.setItem(TOKEN_KEY, token)
}

export function getToken(): string | null {
  if (typeof window === 'undefined') return null
  return sessionStorage.getItem(TOKEN_KEY)
}

export function logout() {
  sessionStorage.removeItem(TOKEN_KEY)
  window.location.href = '/login'
}

export async function login(email: string, password: string) {
  const formData = new URLSearchParams()
  formData.set('username', email)
  formData.set('password', password)

  const response = await fetch(`${API_URL}/auth/login`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded',
    },
    body: formData,
  })

  const data = await response.json()

  if (!response.ok) {
    throw new Error(typeof data.detail === 'string' ? data.detail : 'Login failed')
  }

  saveToken(data.access_token)
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const headers = new Headers(options.headers)
  const token = getToken()

  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  if (
    options.body &&
    !(options.body instanceof FormData) &&
    !headers.has('Content-Type')
  ) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers,
  })

  if (response.status === 401 && path !== '/auth/change-password') {
    logout()
    throw new Error('Session expired. Please log in again.')
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = body?.detail
    throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map((item: {loc?: string[]; msg?: string}) => [item.loc?.slice(1).join('.'), item.msg].filter(Boolean).join(': ')).join('; ') : `Request failed (${response.status})`)
  }

  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}


export function write<T>(path: string, method: 'POST' | 'PATCH' | 'DELETE', data?: unknown) {
  return apiFetch<T>(path, {method, body: data === undefined ? undefined : JSON.stringify(data)})
}

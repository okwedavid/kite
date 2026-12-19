import { useEffect, useState } from 'react'

export { regionalCenter } from './region'
export const categories = ['mobility', 'safety', 'health', 'services', 'logistics', 'other'] as const
export type RecordData = Record<string, unknown>
export type Signal = RecordData & { id: string | number; title: string; category: string; location: string }
export type Listing<T = RecordData> = { items: T[]; total: number; limit: number; offset: number }
export const asRecord = (value: unknown): RecordData => value && typeof value === 'object' && !Array.isArray(value) ? value as RecordData : {}
export const label = (value: unknown, fallback = '—'): string => typeof value === 'string' && value.trim() ? value : typeof value === 'number' ? String(value) : typeof value === 'boolean' ? (value ? 'Yes' : 'No') : fallback
export const pretty = (value: string) => value.replaceAll('_', ' ').replaceAll('-', ' ')
export const dateLabel = (value: unknown) => {
  const date = new Date(label(value, ''))
  return Number.isNaN(date.getTime()) ? 'Not available' : date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}
export function safeLink(value: unknown) {
  try { const url = new URL(label(value, '')); return ['https:', 'http:'].includes(url.protocol) ? url.href : undefined } catch { return undefined }
}
export function queryString(values: Record<string, string | number>) {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) if (value !== '') search.set(key, String(value))
  const query = search.toString()
  return query ? `?${query}` : ''
}
function apiOrigin() {
  const configured = String(import.meta.env.VITE_API_ORIGIN ?? '').trim()
  const url = new URL(configured || window.location.origin)
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
  if ((url.protocol !== 'https:' && !(local && url.protocol === 'http:')) || url.username || url.password || url.pathname !== '/' || url.search || url.hash) {
    throw new Error('The API must use an HTTPS origin or a local development origin.')
  }
  return configured ? url.origin : ''
}
async function apiFetch(path: string, options: RequestInit, accept: string): Promise<Response> {
  const headers = new Headers(options.headers)
  headers.set('Accept', accept)
  if (options.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const response = await fetch(`${apiOrigin()}/api/v1${path}`, { ...options, headers, ...(headers.has('Authorization') ? { redirect: 'error', cache: 'no-store', credentials: 'omit' } as const : {}) })
  if (!response.ok) {
    const body = asRecord(await response.json().catch(() => null))
    const validation = Array.isArray(body.detail) ? body.detail.map(item => {
      const issue = asRecord(item)
      const field = Array.isArray(issue.loc) ? issue.loc.at(-1) : undefined
      const message = label(issue.msg, '')
      return field && message ? `${pretty(String(field))}: ${message}` : message
    }).filter(Boolean).join('; ') : ''
    throw new Error(validation || label(body.detail ?? body.message, `Request failed (${response.status}). Please try again.`))
  }
  return response
}
async function apiResponse<T>(path: string, options: RequestInit = {}): Promise<{ data: T; headers: Headers }> {
  const response = await apiFetch(path, options, 'application/json')
  return { data: response.status === 204 ? undefined as T : await response.json() as T, headers: response.headers }
}
export async function apiStream<T>(path: string, options: RequestInit, onDelta: (text: string) => void): Promise<T> {
  const response = await apiFetch(path, options, 'application/x-ndjson')
  if (!response.body) throw new Error('No answer was received. Please try again.')
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    for (;;) {
      const { done, value } = await reader.read()
      buffer += done ? decoder.decode() + '\n' : decoder.decode(value, { stream: true })
      let newline: number
      while ((newline = buffer.indexOf('\n')) !== -1) {
        const line = buffer.slice(0, newline).trim()
        buffer = buffer.slice(newline + 1)
        if (!line) continue
        const event = asRecord(JSON.parse(line))
        if (event.type === 'delta' && typeof event.text === 'string') onDelta(event.text)
        if (event.type === 'complete' && event.message != null) return event.message as T
        if (event.type === 'error') throw new Error(label(event.message, 'Could not get an answer. Please try again.'))
      }
      if (done) throw new Error('The answer was interrupted. Please try again.')
    }
  } finally {
    void reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}
export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  return (await apiResponse<T>(path, options)).data
}
export function useApi<T>(path: string | null) {
  const [revision, setRevision] = useState(0)
  const [state, setState] = useState<{ path: string | null; revision: number; data?: T; headers?: Headers; error?: string }>({ path: null, revision: -1 })
  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    apiResponse<T>(path, { signal: controller.signal }).then(({ data, headers }) => {
      if (!controller.signal.aborted) setState({ path, revision, data, headers })
    }).catch(error => {
      if (!controller.signal.aborted) setState({ path, revision, error: error instanceof Error ? error.message : 'Service unavailable.' })
    })
    return () => controller.abort()
  }, [path, revision])
  const current = state.path === path && state.revision === revision
  return { data: current ? state.data : undefined, headers: current ? state.headers : undefined, error: current ? state.error : undefined, loading: !!path && !current, reload: () => setRevision(n => n + 1) }
}

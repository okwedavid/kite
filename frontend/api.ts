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
async function apiResponse<T>(path: string, options: RequestInit = {}): Promise<{ data: T; headers: Headers }> {
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  if (options.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const origin = String(import.meta.env.VITE_API_ORIGIN ?? '').trim().replace(/\/+$/, '')
  const response = await fetch(`${origin}/api/v1${path}`, { ...options, headers })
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
  return { data: response.status === 204 ? undefined as T : await response.json() as T, headers: response.headers }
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

import { useCallback, useEffect, useRef, useState } from 'react'

export class ApiError extends Error {
  constructor(message: string, public status: number, public needsApproval = false) { super(message) }
}

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; form?: FormData; headers?: Record<string, string> } = {}): Promise<T> {
  let r: Response
  try {
    r = await fetch('/api/v1' + path, {
      method: opts.method ?? (opts.body || opts.form ? 'POST' : 'GET'),
      headers: { 'x-privai-csrf': '1', ...(opts.body ? { 'content-type': 'application/json' } : {}), ...opts.headers },
      body: opts.form ?? (opts.body ? JSON.stringify(opts.body) : undefined),
    })
  } catch {
    throw new ApiError('PrivAI cannot be reached. Check that the server is running.', 0)
  }
  const data = await r.json().catch(() => null)
  if (!r.ok) {
    if (r.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event('signed-out'))
    throw new ApiError(data?.detail?.message ?? data?.detail ?? `The server answered with an error (${r.status}).`, r.status, data?.detail?.needs_approval)
  }
  if (opts.method || opts.body || opts.form) window.dispatchEvent(new Event('saved'))
  return data
}

/** Loads a path. With keep, the previous result stays on screen while the next one loads. */
export function useApi<T = any>(path: string | null, keep = false) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(!!path)
  const latest = useRef(path)
  latest.current = path
  const reload = useCallback(async () => {
    if (!path) return
    setLoading(true)
    // An answer to an earlier path must not replace the current one
    try { const d = await api<T>(path); if (latest.current === path) { setData(d); setError('') } }
    catch (e) { if (latest.current === path) setError((e as Error).message) }
    finally { if (latest.current === path) setLoading(false) }
  }, [path])
  useEffect(() => { if (!keep) setData(null); setError(''); reload() }, [reload, keep])
  return { data, error, loading, reload, setData }
}

export type Me = { id: string; email: string; department: string; roles: string[]; permissions: string[]; institution: string; edition: string }
export type Finding = { location: string; field: string; entity_type: string; label: string; category: string; level: number; count: number; confidence: number; examples: string[]; methods: string[] }
export type Applied = { location: string; entity_type: string; label: string; action: string; count: number; reason: string; mandatory: boolean }
export type Dim = { dimension: string; label: string; weight: number; score: number; why: string }
export type Artifact = { id: string; parent_id: string | null; mode: string; format: string; classification: string; scan: string; scan_findings: { severity: string; issue: string }[]; release: string; created_at: string; expires_at: string }
export type Job = { id: string; status: string; model: string; provider: string; error: string; latency_ms: number | null; created_at: string; artifacts: Artifact[] }
export type Task = {
  id: string; created_at: string; source: string; purpose: string; provider: string; department: string; records: number
  original_score: number; residual_score: number; risk_reduction: number | null; classification: string; residual_classification: string
  decision: string; status: string; policy_version: number; findings: Finding[]; transformations: Applied[]; before: Dim[]; after: Dim[]
  reasons: { decision: string; reason: string }[]; preview: any; instructions: string; token_count: number; token_types: string[]; stale: string | null; jobs: Job[]
}
export type Provider = { id: string; label: string; external: boolean; available: boolean; models: string[]; default_model: string; uses_ai_model: boolean }

export type Start = { first_use: boolean; steps: { id: string; done: boolean }[] }

export const count = (n: number, one: string, many = one + 's') => `${n.toLocaleString()} ${n === 1 ? one : many}`
export const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
export const words = (s: string) => { const t = s.replace(/_/g, ' ').toLowerCase().replace(/\bapi ?key/g, 'API key').replace(/\bai\b/g, 'AI'); return t.charAt(0).toUpperCase() + t.slice(1) }

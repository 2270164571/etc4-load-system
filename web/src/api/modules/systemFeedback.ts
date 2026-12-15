import { requestJson } from '../client'

export interface SystemAttachment {
  filename: string
  original_filename: string
  size: number
  url: string
}

export interface MySystemFeedbackItem {
  id: string
  kind: 'bug' | 'suggestion'
  module: string
  module_label: string
  severity?: 'blocker' | 'major' | 'minor'
  severity_label?: string
  category?: string
  category_label?: string
  priority?: 'high' | 'medium' | 'low'
  priority_label?: string
  title: string
  description?: string
  expected_result?: string
  pain_point?: string
  proposal?: string
  include_env?: boolean
  env_snapshot?: Record<string, unknown> | null
  attachments: SystemAttachment[]
  created_at: string
  updated_at: string
  delivery_status: 'delivered' | 'queued'
  delivery_error?: string
  status: string
  status_label: string
  admin_reply: string
  fixed_version?: string
  roadmap_id?: string
  shipped_version?: string
  official_updated_at?: string
}

export interface PublicRoadmapItem {
  id: string
  module: string
  module_label: string
  title: string
  description: string
  status: 'evaluating' | 'planned' | 'in_progress' | 'upcoming' | 'shipped'
  status_label: string
  target_version: string
  sort_order: number
  source: string
  linked_suggestion_ids: string[]
  updated_at: string
  related_to_me?: boolean
}

export interface PublicChangelogItem {
  id: string
  change_type: 'bug_fix' | 'improvement'
  change_type_label: string
  version: string
  release_date: string
  module: string
  module_label: string
  title: string
  description: string
  source_ids: string[]
  roadmap_id: string
  updated_at: string
  related_to_me?: boolean
}

export interface SystemFeedbackTaxonomy {
  modules: Record<string, string>
  suggestion_modules: Record<string, string>
  bug_severities: Record<string, string>
  bug_statuses: Record<string, string>
  suggestion_categories: Record<string, string>
  suggestion_priorities: Record<string, string>
  suggestion_statuses: Record<string, string>
  roadmap_statuses: Record<string, string>
  changelog_types: Record<string, string>
  env_defaults: {
    app_version: string
    official_release_version: string
    os: string
    python_version: string
  }
}

async function reqJson<T>(url: string, init?: RequestInit): Promise<T> {
  return requestJson<T>(url, {
    method: init?.method,
    body: init?.body,
    headers: init?.headers as Record<string, string> | undefined,
    signal: init?.signal ?? undefined,
  })
}

function buildQs(params: Record<string, string | undefined>): string {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v && v !== 'all') qs.set(k, v)
  }
  const s = qs.toString()
  return s ? `?${s}` : ''
}

export async function fetchSystemFeedbackTaxonomy(): Promise<SystemFeedbackTaxonomy> {
  return reqJson('/api/system-feedback/taxonomy')
}

export async function fetchPublicRoadmap(params: { module?: string; status?: string } = {}): Promise<{
  items: PublicRoadmapItem[]
  total: number
  has_synced: boolean
  updated_at: string | null
}> {
  return reqJson(`/api/system-feedback/roadmap${buildQs(params)}`)
}

export async function fetchPublicChangelog(params: {
  change_type?: string
  module?: string
  q?: string
} = {}): Promise<{
  items: PublicChangelogItem[]
  total: number
  has_synced: boolean
  updated_at: string | null
}> {
  return reqJson(`/api/system-feedback/changelog${buildQs(params)}`)
}

export async function fetchMySystemFeedback(params: { kind?: string; status?: string } = {}): Promise<{
  items: MySystemFeedbackItem[]
  total: number
  queued_count: number
}> {
  return reqJson(`/api/system-feedback/mine${buildQs(params)}`)
}

export async function syncSystemFeedbackNow(): Promise<{
  synced_domains: string[]
  pruned?: number
  retried_queued: number
  errors: string[]
  synced_at: string
}> {
  return reqJson('/api/system-feedback/sync', { method: 'POST' })
}

export async function submitSystemBug(payload: {
  module: string
  severity: string
  title: string
  description: string
  expected_result: string
  include_env: boolean
  env_snapshot: Record<string, unknown> | null
  files: File[]
}): Promise<MySystemFeedbackItem> {
  const form = new FormData()
  form.append('module', payload.module)
  form.append('severity', payload.severity)
  form.append('title', payload.title)
  form.append('description', payload.description)
  form.append('expected_result', payload.expected_result)
  form.append('include_env', String(payload.include_env))
  if (payload.include_env && payload.env_snapshot) {
    form.append('env_snapshot', JSON.stringify(payload.env_snapshot))
  }
  for (const f of payload.files) {
    form.append('files', f, f.name)
  }
  return reqJson('/api/system-feedback/bugs', { method: 'POST', body: form })
}

export async function submitSystemSuggestion(payload: {
  module: string
  category: string
  priority: string
  title: string
  pain_point: string
  proposal: string
  files: File[]
}): Promise<MySystemFeedbackItem> {
  const form = new FormData()
  form.append('module', payload.module)
  form.append('category', payload.category)
  form.append('priority', payload.priority)
  form.append('title', payload.title)
  form.append('pain_point', payload.pain_point)
  form.append('proposal', payload.proposal)
  for (const f of payload.files) {
    form.append('files', f, f.name)
  }
  return reqJson('/api/system-feedback/suggestions', { method: 'POST', body: form })
}

export async function retryMySystemFeedback(itemId: string): Promise<MySystemFeedbackItem> {
  return reqJson(`/api/system-feedback/mine/${encodeURIComponent(itemId)}/retry`, { method: 'POST' })
}

import { requestJson } from '../client'
import type { CropRegion, Part, Preview } from '../types'
import type {
  CommunityPatchDetail,
  CommunityPatchItem,
  ConflictDetail,
  ConflictSummary,
  FeedbackTaxonomy,
  ImportPatchPreview,
  LocalOverrideWorkspace,
  MediaSummary,
  MyFeedbackItem,
  MySubmissionItem,
  MyUploadedPatchItem,
  PatchPublishPreview,
  RegionExtractResult,
  SimilarFeedback,
  SubmissionPrecheck,
  SubmissionTaxonomy,
  SyncCheckExamDiff,
  SyncCheckResult,
  SyncPullResult,
  SyncSettings,
  SyncStatus,
  SyncTestResult,
  RemoteAuthStatus,
  PdfModelsStatus,
} from '../community-types'

const req = <T>(url: string, method = 'GET', body?: unknown) => requestJson<T>(url, { method, body })

export const communityApi = {
  // Sync & Conflicts
  syncStatus: () => req<SyncStatus>('/api/sync/status'),
  syncCheck: () => req<SyncCheckResult>('/api/sync/check', 'POST', {}),
  syncCheckExamDiff: (examId: string) => req<SyncCheckExamDiff>(`/api/sync/check/${encodeURIComponent(examId)}/diff`),
  syncPull: (
    options?:
      | string[]
      | {
          exam_ids?: string[]
          include_exam_data?: boolean
          media_types?: ('exam_pdf' | 'answer_pdf' | 'audio')[]
        },
  ) => {
    const payload = Array.isArray(options) ? { exam_ids: options } : (options ?? {})
    return req<SyncPullResult>('/api/sync/pull', 'POST', payload)
  },
  conflicts: () => req<{ count: number; items: ConflictSummary[] }>('/api/sync/conflicts'),
  conflictDetail: (examId: string) => req<ConflictDetail>(`/api/sync/conflicts/${encodeURIComponent(examId)}`),
  resolveConflict: (examId: string, body: { action: 'use_official' | 'keep_local' | 'manual_merge'; merged_parts?: Record<string, unknown>; merged_answers?: Record<string, unknown>; note?: string }) =>
    req<Record<string, unknown>>(`/api/sync/conflicts/${encodeURIComponent(examId)}/resolve`, 'POST', body),

  // Local Override
  getOverride: (examId: string) => req<LocalOverrideWorkspace>(`/api/exams/${encodeURIComponent(examId)}/local-override`),
  saveOverride: (examId: string, body: { parts_data: Record<string, unknown>; base_revision?: number; note?: string }) =>
    req<LocalOverrideWorkspace>(`/api/exams/${encodeURIComponent(examId)}/local-override`, 'PUT', body),
  revertOverride: (examId: string, parts?: string[]) =>
    req<LocalOverrideWorkspace>(`/api/exams/${encodeURIComponent(examId)}/local-override/revert`, 'POST', parts ? { parts } : {}),
  previewOverride: (examId: string, parts_data?: Record<string, unknown>) =>
    req<Preview>(`/api/exams/${encodeURIComponent(examId)}/local-override/preview`, 'POST', parts_data ? { parts_data } : {}),
  extractOverrideRegions: (examId: string, body: { part: Part; regions: CropRegion[]; strategy: 'rapidocr' | 'pymupdf' | 'auto' | 'marker' }) =>
    req<RegionExtractResult>(`/api/exams/${encodeURIComponent(examId)}/local-override/extract-regions`, 'POST', body),
  exportPatchUrl: (examId: string) => `/api/exams/${encodeURIComponent(examId)}/local-override/export-patch`,
  getPatchPublishPreview: (examId: string) =>
    req<PatchPublishPreview>(`/api/exams/${encodeURIComponent(examId)}/patch-preview`),
  publishExamPatches: (examId: string, body: { exam_parts: string[]; answer_parts: string[]; note?: string; contributor?: string; also_submit?: boolean }) =>
    req<{ exam_id: string; count: number; items: MyUploadedPatchItem[]; also_submit?: boolean }>(`/api/exams/${encodeURIComponent(examId)}/publish-patches`, 'POST', body),
  previewImportPatch: (file: File) => {
    const fd = new FormData()
    fd.append('file', file, file.name)
    return req<ImportPatchPreview>('/api/local-override/import-patch/preview', 'POST', fd)
  },
  importLocalPatch: (file: File, options?: { parts?: string[]; confirm_overwrite?: boolean }) => {
    const fd = new FormData()
    fd.append('file', file, file.name)
    if (options?.parts) fd.append('parts', JSON.stringify(options.parts))
    if (options?.confirm_overwrite) fd.append('confirm_overwrite', 'true')
    return req<{ exam_id: string; exam_title: string; applied_parts: Part[] }>('/api/local-override/import-patch', 'POST', fd)
  },

  // Community Patches
  listPatches: (params?: { exam_id?: string; status?: string; patch_kind?: string; q?: string }) => {
    const q = new URLSearchParams()
    if (params?.exam_id) q.set('exam_id', params.exam_id)
    if (params?.status) q.set('status', params.status)
    if (params?.patch_kind) q.set('patch_kind', params.patch_kind)
    if (params?.q) q.set('q', params.q)
    const suffix = q.toString() ? `?${q.toString()}` : ''
    return req<{ count: number; items: CommunityPatchItem[] }>(`/api/community-patches${suffix}`)
  },
  refreshPatches: () => req<{ count: number; updated_at?: string | null }>('/api/community-patches/refresh', 'POST', {}),
  myPatches: () => req<{ count: number; items: MyUploadedPatchItem[] }>('/api/community-patches/mine'),
  withdrawMyPatch: (patchId: string) =>
    req<{ patch_id: string; withdrawn: boolean }>(`/api/community-patches/${encodeURIComponent(patchId)}/withdraw`, 'POST', {}),
  getPatch: (patchId: string) => req<CommunityPatchDetail>(`/api/community-patches/${encodeURIComponent(patchId)}`),
  applyPatch: (patchId: string, body: { parts?: string[]; confirm_overwrite?: boolean }) =>
    req<Record<string, unknown>>(`/api/community-patches/${encodeURIComponent(patchId)}/apply`, 'POST', body),
  revertPatch: (patchId: string) =>
    req<Record<string, unknown>>(`/api/community-patches/${encodeURIComponent(patchId)}/revert`, 'POST', {}),

  // Feedback
  feedbackTaxonomy: () => req<FeedbackTaxonomy>('/api/feedback/taxonomy'),
  similarFeedback: (exam_id: string, category: string, part_key?: string) => {
    const q = new URLSearchParams({ exam_id, category })
    if (part_key) q.set('part_key', part_key)
    return req<{ count: number; items: SimilarFeedback[] }>(`/api/feedback/similar?${q.toString()}`)
  },
  uploadScreenshot: (file: File | Blob, filename = 'capture.png') => {
    const fd = new FormData()
    fd.append('file', file, filename)
    return req<{ attachment_id: string; filename: string; size: number; url: string }>('/api/feedback/screenshots', 'POST', fd)
  },
  submitFeedback: (body: {
    exam_id: string
    category: string
    subtype_code: string
    details: Record<string, unknown>
    screenshot_attachment_id?: string | null
    reporter?: string
  }) => req<MyFeedbackItem>('/api/feedback', 'POST', body),
  upvoteFeedback: (ticketId: string) =>
    req<{ ticket_id: string; upvoted: boolean; duplicate: boolean; message: string }>(`/api/feedback/${encodeURIComponent(ticketId)}/upvote`, 'POST', {}),
  myFeedback: () => req<{ count: number; items: MyFeedbackItem[] }>('/api/feedback/mine'),
  syncFeedback: () =>
    req<{ synced_domains: string[]; pruned: number; errors: string[]; count: number; items: MyFeedbackItem[] }>(
      '/api/feedback/sync',
      'POST',
      {},
    ),
  withdrawFeedback: (ticketId: string) =>
    req<{ ticket_id: string; withdrawn: boolean }>(`/api/feedback/${encodeURIComponent(ticketId)}/withdraw`, 'POST', {}),

  // Submissions
  submissionTaxonomy: () => req<SubmissionTaxonomy>('/api/submissions/taxonomy'),
  precheckSubmission: (body: {
    submission_type: string
    scenario: string
    filename: string
    size: number
    sha256?: string
    exam_id?: string
    level?: string
    year?: number
    month?: number
    set_number?: number
  }) => req<SubmissionPrecheck>('/api/submissions/precheck', 'POST', body),
  submitContribution: (fd: FormData) => req<MySubmissionItem>('/api/submissions', 'POST', fd),
  mySubmissions: () => req<{ count: number; items: MySubmissionItem[] }>('/api/submissions/mine'),
  syncSubmissions: () =>
    req<{ synced_domains: string[]; pruned: number; errors: string[]; count: number; items: MySubmissionItem[] }>(
      '/api/submissions/sync',
      'POST',
      {},
    ),
  withdrawSubmission: (submissionId: string) =>
    req<{ submission_id: string; withdrawn: boolean }>(`/api/submissions/${encodeURIComponent(submissionId)}/withdraw`, 'POST', {}),

  // Media
  mediaSummary: () => req<MediaSummary>('/api/media/summary'),
  uploadLocalMedia: (examId: string, mediaType: 'exam_pdf' | 'answer_pdf' | 'audio', file: File) => {
    const fd = new FormData()
    fd.append('media_type', mediaType)
    fd.append('file', file, file.name)
    return req<Record<string, unknown>>(`/api/media/exams/${encodeURIComponent(examId)}`, 'POST', fd)
  },
  deleteLocalMedia: (examId: string, mediaType: 'exam_pdf' | 'answer_pdf' | 'audio') =>
    req<{ deleted: boolean }>(`/api/media/exams/${encodeURIComponent(examId)}/${mediaType}`, 'DELETE'),
  importMediaPack: (folder_path: string) =>
    req<{ imported: number; skipped: number; errors: string[] }>('/api/media/import-pack', 'POST', { folder_path }),

  // Settings & Telemetry
  getSyncSettings: () => req<SyncSettings>('/api/settings/sync'),
  saveSyncSettings: (body: Partial<SyncSettings>) => req<SyncSettings>('/api/settings/sync', 'PUT', body),
  testSyncSettings: () => req<SyncTestResult>('/api/settings/sync/test', 'POST', {}),
  getRemoteAuthStatus: (verify = false) =>
    req<RemoteAuthStatus>(`/api/settings/sync/auth/status?verify=${verify ? 'true' : 'false'}`),
  saveRemoteAuthKey: (body: { access_key?: string; clear?: boolean }) =>
    req<RemoteAuthStatus>('/api/settings/sync/auth/key', 'POST', body),
  getRemoteAuthLoginUrl: () => req<{ login_url: string }>('/api/settings/sync/auth/login-url'),
  getPdfModels: () => req<PdfModelsStatus>('/api/settings/pdf-models'),
  savePdfModels: (body: import('../community-types').PdfModelsConfigUpdate) =>
    req<PdfModelsStatus>('/api/settings/pdf-models', 'PUT', body),
  detectPdfModels: () => req<PdfModelsStatus>('/api/settings/pdf-models/detect', 'POST', {}),
  testPdfModels: () => req<import('../community-types').PdfModelApiTestResult>('/api/settings/pdf-models/test', 'POST', {}),
  getAppUpdateStatus: () => req<import('../community-types').AppUpdateStatus>('/api/app-update/status'),
  saveAppUpdateConfig: (body: { update_base_url?: string }) =>
    req<import('../community-types').AppUpdateStatus>('/api/app-update/config', 'PUT', body),
  checkAppUpdate: () => req<import('../community-types').AppUpdateCheckResult>('/api/app-update/check', 'POST', {}),
  applyAppUpdate: () => req<import('../community-types').AppUpdateApplyResult>('/api/app-update/apply', 'POST', {}),
  rollbackAppUpdate: () => req<import('../community-types').AppUpdateRollbackResult>('/api/app-update/rollback', 'POST', {}),
  heartbeat: () => req<{ enabled: boolean; recorded: boolean }>('/api/telemetry/heartbeat', 'POST', {}),
  recordEvent: (type: 'exam_view' | 'check_update' | 'patch_apply', exam_id?: string, patch_id?: string) =>
    req<{ enabled: boolean; recorded: boolean }>('/api/telemetry/events', 'POST', { type, exam_id, patch_id }),
}

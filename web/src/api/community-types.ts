import type { AnswerMaterial, AnswerResult } from './answer-types'
import type { Level, Part, PartQuality, Preview } from './types'

export interface SyncProgress {
  running: boolean
  phase: 'idle' | 'exams' | 'media' | 'domains'
  total_files: number
  completed_files: number
  total_bytes: number
  completed_bytes: number
  current_file: string
}

export interface CompactPartDiff {
  part: string
  label: string
  change_type?: 'added' | 'modified' | 'removed' | string
  change_count: number
  summary: string
  fields: FieldDiffItem[]
  base_preview?: Preview
  preview?: Preview
  before?: unknown
  after?: unknown
}

export interface CompactAnswerDiff {
  unit_id: string
  label: string
  change_type: 'added' | 'modified' | 'removed' | string
  change_count: number
  summary: string
  fields: FieldDiffItem[]
  base_preview?: Preview
  preview?: Preview
  before?: unknown
  after?: unknown
}

export interface CompactMediaDiff {
  media_type: 'exam_pdf' | 'answer_pdf' | 'audio' | string
  label: string
  change_type: 'added' | 'modified' | 'removed' | string
  summary: string
  before?: { filename: string; size: number; sha256: string } | null
  after?: { filename: string; size: number; sha256: string } | null
}

export interface LocalChangeSummary {
  exam_id: string
  title: string
  sync_status: string
  modified_parts: string[]
  modified_part_labels: string[]
  part_diffs: CompactPartDiff[]
  modified_answer_units: string[]
  modified_answer_labels: string[]
  answer_diffs: CompactAnswerDiff[]
  modified_media?: string[]
  modified_media_labels?: string[]
  media_diffs?: CompactMediaDiff[]
  updated_at?: string | null
}

export interface PullUpdatedDetail {
  exam_id: string
  exam_uid?: string | null
  replaced?: boolean
  title: string
  from_version?: string
  to_version?: string
  outcome: string
  changed_parts: string[]
  changed_part_labels: string[]
  part_diffs: CompactPartDiff[]
  changed_answer_units: string[]
  changed_answer_labels: string[]
  answer_diffs: CompactAnswerDiff[]
  changed_media?: string[]
  changed_media_labels?: string[]
  media_diffs?: CompactMediaDiff[]
}

export interface SyncStatus {
  mode: 'local_dir' | 'local_http' | 'remote_http'
  auto_check_on_startup: boolean
  official_release_id: string | null
  official_release_version?: string | null
  official_release_major?: number | null
  official_published_at: string | null
  official_exam_count: number
  local_modified_count: number
  local_answer_exam_count?: number
  local_answer_unit_count?: number
  local_media_exam_count?: number
  local_changes?: LocalChangeSummary[]
  conflict_count: number
  conflict_exam_ids: string[]
  last_check_at: string | null
  last_sync_at: string | null
  last_check_summary: SyncCheckResult | null
  last_pull_summary?: {
    release_id: string | null
    release_version?: string | null
    synced_at: string
    counts?: SyncPullResult['counts']
    answer_updated?: string[]
    updated_details?: PullUpdatedDetail[]
  } | null
  last_patch_notices: PatchNotice[]
  sync_progress?: SyncProgress
}

export interface PatchNotice {
  exam_id: string
  patch_id: string
  status: 'merged' | 'taken_down' | 'conflict'
  message: string
}

export interface SyncCheckResult {
  has_updates: boolean
  local_release_id: string | null
  local_release_version?: string | null
  upstream_release_id: string | null
  upstream_release_version?: string | null
  upstream_published_at: string | null
  upstream_note: string
  added_count: number
  modified_count: number
  replaced_count?: number
  deleted_count: number
  media_pending_count?: number
  media_pending_bytes?: number
  media_added_count?: number
  media_updated_count?: number
  media_removed_count?: number
  media_pending_by_type?: Record<
    'exam_pdf' | 'answer_pdf' | 'audio',
    {
      pending_count: number
      pending_bytes: number
      added_count: number
      updated_count: number
      removed_count: number
    }
  >
  media_changed_exam_ids?: string[]
  domains_changed: string[]
  added: {
    exam_id: string
    exam_uid?: string | null
    title: string
    revision: number
    version?: string
    changelog: string
    changed_parts: string[]
    changed_part_labels?: string[]
    changed_answer_units?: string[]
    changed_answer_labels?: string[]
    answer_changelog?: string
    changed_media?: string[]
    changed_media_labels?: string[]
  }[]
  modified: {
    exam_id: string
    exam_uid?: string | null
    local_exam_uid?: string | null
    upstream_exam_uid?: string | null
    replaced?: boolean
    title: string
    local_revision: number
    upstream_revision: number
    local_version?: string
    upstream_version?: string
    changelog: string
    changed_parts: string[]
    changed_part_labels?: string[]
    part_diffs?: CompactPartDiff[]
    changed_answer_units?: string[]
    changed_answer_labels?: string[]
    answer_changelog?: string
    answer_diffs?: CompactAnswerDiff[]
    changed_media?: string[]
    changed_media_labels?: string[]
    media_changelog?: string
    media_diffs?: CompactMediaDiff[]
    local_modified: boolean
    local_answer_modified?: boolean
    will_part_conflict?: boolean
    will_answer_conflict?: boolean
    will_conflict: boolean
    has_body_change?: boolean
    diffs_loaded?: boolean
    patch_rel_path?: string
  }[]
  deleted: { exam_id: string; title: string; local_revision: number; local_version?: string; local_modified: boolean }[]
  checked_at: string
}

export interface SyncCheckExamDiff {
  exam_id: string
  replaced?: boolean
  changed_parts: string[]
  changed_part_labels: string[]
  part_diffs: CompactPartDiff[]
  changed_answer_units: string[]
  changed_answer_labels: string[]
  answer_changelog: string
  answer_diffs: CompactAnswerDiff[]
  diffs_loaded: boolean
}

export interface SyncPullResult {
  release_id: string | null
  release_version?: string | null
  synced_at: string
  partial: boolean
  added: string[]
  updated: string[]
  replaced?: string[]
  aligned?: string[]
  auto_merged: string[]
  auto_absorbed: string[]
  conflicts: string[]
  deleted: string[]
  answer_updated?: string[]
  updated_details?: PullUpdatedDetail[]
  synced_domains: string[]
  media?: {
    downloaded: number
    skipped: number
    removed: number
    downloaded_bytes: number
    errors: { exam_id: string; media_type: string; message: string }[]
  }
  patch_notices: PatchNotice[]
  errors: { exam_id: string; message: string }[]
  counts: {
    added: number
    updated: number
    replaced?: number
    aligned?: number
    auto_merged: number
    auto_absorbed: number
    conflicts: number
    deleted: number
    answer_updated?: number
    errors: number
    media_downloaded?: number
    media_skipped?: number
    media_removed?: number
    media_errors?: number
    media_downloaded_bytes?: number
  }
}

export interface ConflictSummary {
  exam_id: string
  title: string
  replaced_official_exam?: boolean
  base_revision: number
  base_version?: string
  official_revision: number
  official_version?: string
  source_type: string
  applied_patch_id: string | null
  conflict_parts: Part[]
  conflict_part_labels: string[]
  conflict_answer_units?: string[]
  conflict_answer_labels?: string[]
  modified_parts: Part[]
  official_changelog: string
  updated_at: string | null
}

export interface FieldDiffItem {
  path: string
  before: unknown
  after: unknown
}

export interface PartDiff {
  part: Part
  label: string
  before_sha256: string
  after_sha256: string
  change_count: number
  fields: FieldDiffItem[]
  before: unknown
  after: unknown
}

export interface ConflictDetail {
  exam_id: string
  title: string
  base_revision: number
  base_version?: string
  official_revision: number
  official_version?: string
  official_changelog: string
  source_type: string
  applied_patch_id: string | null
  conflict_parts: Part[]
  conflict_answer_units?: string[]
  comparisons: {
    part: Part
    label: string
    official_value: unknown
    local_value: unknown
    fields: FieldDiffItem[]
  }[]
  answer_comparisons?: {
    unit_id: string
    label: string
    official_value: unknown
    local_value: unknown
    fields: FieldDiffItem[]
  }[]
  all_diffs: PartDiff[]
  all_answer_diffs?: CompactAnswerDiff[]
}

export interface RegionExtractResult {
  part: Part
  data: Record<string, unknown> | null
  raw_text: string
  regions_count: number
  extractor: string
}

export interface LocalOverrideOmissionSpec {
  part: Part
  state: 'omitted' | 'not_provided'
  quote?: string
  page?: number
  source_ids?: string[]
  exact?: boolean
}

export interface LocalOverrideWorkspace {
  exam_id: string
  title: string
  metadata?: {
    id?: string
    level?: Level
    year?: number
    month?: number
    set_number?: number
    title?: string
    page_start?: number
    page_end?: number | null
  }
  official_revision: number
  official_version?: string
  base_revision: number
  base_version?: string
  local_modified: boolean
  local_source: 'official' | 'user_edit' | 'community_patch'
  applied_patch_id: string | null
  modified_parts: Part[]
  sync_status: string
  conflict_parts: Part[]
  note: string
  updated_at: string | null
  has_exam_pdf?: boolean
  has_answer_pdf?: boolean
  has_audio?: boolean
  media_layers?: {
    exam_pdf?: 'local' | 'official' | null
    answer_pdf?: 'local' | 'official' | null
    audio?: 'local' | 'official' | null
  }
  media_files?: {
    exam_pdf?: { filename: string; size: number; source_layer: 'local' | 'official' } | null
    answer_pdf?: { filename: string; size: number; source_layer: 'local' | 'official' } | null
    audio?: { url: string; filename: string; size: number; shared_with?: string[]; source_layer: 'local' | 'official' } | null
  }
  quality?: Record<Part, PartQuality>
  omission_specs?: LocalOverrideOmissionSpec[]
  parts: Record<Part, { part: Part; label: string; modified: boolean; conflict: boolean; official: unknown; effective: unknown }>
  diffs: PartDiff[]
  answer_diffs?: CompactAnswerDiff[]
  media_diffs?: CompactMediaDiff[]
}

export interface PatchMediaInfo {
  media_type: 'exam_pdf' | 'answer_pdf' | 'audio'
  media_label: string
  rel_path: string
  filename: string
  sha256?: string
  size?: number
}

export interface CommunityPatchItem {
  patch_id: string
  submission_id?: string | null
  patch_kind?: 'exam_patch' | 'answer_patch' | 'media_patch'
  patch_kind_label?: string
  exam_id: string
  level?: 'cet4' | 'cet6' | ''
  exam_title: string
  badge: string
  base_revision: number
  base_version?: string | null
  is_mine?: boolean
  status: 'compatible' | 'conflict' | 'merged' | 'taken_down'
  raw_status: string
  status_label: string
  adoption_count: number
  changed_parts: Part[]
  changed_part_labels: string[]
  changed_answer_units?: string[]
  media_info?: PatchMediaInfo | null
  summary_items: string[]
  summary_text: string
  note: string
  applied_locally: boolean
  applied_parts: Part[]
  created_at: string | null
  updated_at: string | null
}

export interface PatchContentSlide {
  id: string
  part: Part
  label: string
  slide_kind: 'exam_part' | 'answer_unit'
  change_count: number
  base_preview?: Preview
  preview?: Preview
  unit?: AnswerMaterial
  answer_result?: AnswerResult | null
  fields?: FieldDiffItem[]
  before?: unknown
  after?: unknown
}

export interface CommunityPatchDetail extends CommunityPatchItem {
  local_official_revision: number
  can_apply: boolean
  diffs: PartDiff[]
  answer_diffs?: CompactAnswerDiff[]
  slides?: PatchContentSlide[]
}

export interface MyUploadedPatchItem {
  patch_id: string
  patch_kind: 'exam_patch' | 'answer_patch'
  patch_kind_label: string
  exam_id: string
  exam_title: string
  base_revision: number
  changed_parts: Part[]
  changed_part_labels: string[]
  note: string
  also_submitted?: boolean
  submission_id?: string | null
  status: string
  status_label: string
  adoption_count: number
  synced_to_community?: boolean
  created_at?: string | null
  updated_at?: string | null
}

export interface PatchPublishPartItem {
  part: Part
  label: string
  unit_ids?: string[]
  change_count: number
  summary: string
  fingerprint: string
  already_submitted: boolean
  existing_ref?: string | null
}

export interface PatchPublishPreview {
  exam_id: string
  exam_title: string
  official_revision: number
  official_version?: string | null
  exam_parts: PatchPublishPartItem[]
  answer_parts: PatchPublishPartItem[]
}

export interface ImportPatchPreview {
  exam_id: string
  exam_title: string
  official_revision: number
  official_version?: string | null
  has_existing_override: boolean
  changed_parts: { part: Part; label: string; change_count: number }[]
}

export interface FeedbackSubtypeDef {
  code: string
  label: string
  description: string
  require_note: boolean
}

export interface FeedbackCategoryDef {
  code: string
  label: string
  description: string
  subtypes: FeedbackSubtypeDef[]
}

export interface FeedbackTaxonomy {
  categories: Record<string, FeedbackCategoryDef>
  part_labels: Record<string, string>
  meta_field_labels: Record<string, string>
  status_labels: Record<string, string>
}

export interface SimilarFeedback {
  id: string
  exam_id: string
  category: string
  category_label: string
  subtype_code: string
  subtype: string
  part_label: string
  question_no: string
  summary: string
  status: string
  status_label: string
  upvotes: number
  upvoted_by_me: boolean
  created_at: string | null
}

export interface MyFeedbackItem {
  id: string
  exam_id: string
  exam_title: string
  revision: number
  exam_version?: string
  category: string
  category_label: string
  subtype_code: string
  subtype: string
  details: Record<string, unknown>
  status: string
  status_label: string
  resolution_note?: string
  close_reason_code?: string
  close_reason_label?: string
  fixed_revision?: number | null
  fixed_version?: string | null
  delivered?: boolean
  delivery_channel?: string
  local_screenshot_id?: string | null
  synced_from_official: boolean
  created_at: string
  updated_at: string
}

export interface SubmissionTypeDef {
  code: string
  label: string
  description: string
  extensions: string[]
  max_bytes: number
}

export interface SubmissionTaxonomy {
  submission_types: Record<string, SubmissionTypeDef>
  scenarios: Record<string, string>
  status_labels: Record<string, string>
}

export interface SubmissionPrecheck {
  ok: boolean
  target_exam_id: string | null
  duplicate: boolean
  errors: string[]
  warnings: string[]
}

export interface MySubmissionItem {
  id: string
  submission_type: string
  submission_type_label: string
  scenario: string
  scenario_label: string
  target_exam_id: string
  target_metadata?: { title?: string }
  note: string
  status: string
  status_label: string
  reject_reason_label?: string
  review_note?: string
  file?: { original_filename?: string; size?: number; sha256?: string }
  synced_from_official: boolean
  created_at: string
  updated_at: string
}

export interface MediaSummary {
  total_exams: number
  coverage: { exam_pdf: number; answer_pdf: number; audio: number }
  official_coverage?: { exam_pdf: number; answer_pdf: number; audio: number }
  local_overrides: { exam_pdf: number; answer_pdf: number; audio: number }
  disk_bytes: { local_media: number; official_media: number }
}

export interface SyncSettings {
  mode: 'local_dir' | 'local_http' | 'remote_http'
  releases_dir: string
  inbox_dir: string
  admin_base_url: string
  release_base_url: string
  inbox_api_url: string
  auto_check_on_startup: boolean
  telemetry_enabled: boolean
  timeout_seconds: number
  client_id: string
  local_sync_available?: boolean
}

export interface SyncTestResult {
  ok: boolean
  mode: string
  readable: boolean
  writable: boolean
  upstream_release_id: string | null
  upstream_exam_count: number
  message: string
}

export interface RemoteAuthVerifyResult {
  ok: boolean
  valid: boolean
  key_type?: string
  permanent?: boolean
  github_login?: string
  expires_at?: number
  days_left?: number
  status?: number
  message: string
}

export interface RemoteAuthStatus {
  has_access_key: boolean
  access_key_masked: string
  key_type?: string
  permanent?: boolean
  github_login: string
  expires_at: number
  days_left: number
  expired: boolean
  updated_at: string
  mode?: string
  remote_configured?: boolean
  verified?: RemoteAuthVerifyResult | null
}

export type PdfModelRunMode = 'builtin' | 'local' | 'remote_api'
export type PdfLocalEngine = 'mineru' | 'marker'

export interface PdfModelEngineStatus {
  available: boolean
  version: string
  message: string
}

export interface PdfModelsConfig {
  mode: PdfModelRunMode
  local_engine: PdfLocalEngine
  python_executable: string
  base_url: string
  model: string
  timeout: number
  has_key: boolean
}

export interface PdfModelsConfigUpdate {
  mode?: PdfModelRunMode
  local_engine?: PdfLocalEngine
  python_executable?: string
  base_url?: string
  model?: string
  timeout?: number
  api_key?: string
  clear_key?: boolean
}

export interface PdfModelsStatus {
  config: PdfModelsConfig
  resolved_python: string
  rapidocr: PdfModelEngineStatus
  marker: PdfModelEngineStatus
  mineru: PdfModelEngineStatus
}

export interface PdfModelApiTestResult {
  ok: boolean
  latency_ms: number | null
  status_code: number | null
  message: string
}

export type AppInstallMode = 'source' | 'windows_exe' | 'macos_app' | 'linux_bin'

export interface AppUpdateStatus {
  app_version: string
  builtin_version: string
  staged_version: string
  runtime_version: number
  install_mode: AppInstallMode
  update_base_url: string
  effective_base_url: string
  active_overlay: boolean
  has_staged_overlay: boolean
  has_previous_overlay: boolean
  pending_restart: boolean
  last_checked_at: string
}

export interface AppUpdateCheckResult {
  ok: boolean
  checked_at: string
  current_version: string
  staged_version: string
  latest_version: string
  tag: string
  published_at: string
  min_runtime_version: number
  runtime_version: number
  install_mode: AppInstallMode
  update_available: boolean
  update_type: 'none' | 'incremental' | 'installer_required'
  changelog: string[]
  bundle: {
    filename: string
    size: number
    sha256: string
    download_url: string
  }
  installer_download_url: string
  message: string
}

export interface AppUpdateApplyResult {
  ok: boolean
  applied: boolean
  pending_restart: boolean
  applied_version: string
  message: string
}

export interface AppUpdateRollbackResult {
  ok: boolean
  pending_restart: boolean
  restored_version: string
  message: string
}

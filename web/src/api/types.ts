export type Part = 'writing' | 'listening' | 'reading_a' | 'reading_b' | 'reading_c' | 'translation'
export type Level = 'cet4' | 'cet6'
export interface ListeningAudio { url:string; filename:string; size:number; shared_with:string[]; source_layer?: 'local'|'official' }
export interface PartQuality { available: boolean; issues: string[]; label: string }
export interface CompletionCandidate { source_id:string; source_title:string; part:Part; question_range:[number,number]; source_hash:string; kind:'exact'|'practice'; via:string[] }
export interface Omission { id:string; exam_id:string; part:Part; question_range:[number,number]; scope:'complete_section'; state:'omitted'|'not_provided'; label:string; evidence:{quote:string;page:number|null;source_pdf:string;source_sha256:string|null;method:string}; option_order:'same'|'different'|'unknown'; verification:'confirmed'|'declared'|'unresolved'; historically_filled:boolean; target_hash:string; candidates:CompletionCandidate[] }
export interface CompletionChoice { exam_id:string; part:Part; source_id:string; source_hash:string; accept_practice:boolean }
export interface CompletionOptions { completion_mode:'original'|'fill'; completion_choices:CompletionChoice[] }
export interface Provenance extends Omission { status:'omitted'|'exact'|'practice'; adopted_source:CompletionCandidate|null }
export interface Exam {
  id: string; level: Level; year: number; month: number; set_number: number; title: string;
  status: 'ready'|'review'|'pending'; scope: 'full'|'partial'; extractor: string;
  page_start: number; page_end: number|null; updated_at: string|null;
  parts: Record<Part,PartQuality>; omissions:Omission[]; audio:ListeningAudio|null;
  official_revision?: number; official_version?: string; base_revision?: number; base_version?: string; local_modified?: boolean;
  local_source?: 'official'|'user_edit'|'community_patch'; applied_patch_id?: string|null;
  modified_parts?: Part[]; sync_status?: 'up_to_date'|'local_ahead'|'conflict'|'orphaned_local';
  conflict_parts?: Part[]; has_exam_pdf?: boolean; has_answer_pdf?: boolean;
  has_official_answers?: boolean; has_local_answers?: boolean;
  open_feedback_count?: number; available_patches_count?: number;
}
export interface Layout { paper:'A4'|'A5'|'Letter'; orientation:'portrait'|'landscape'; margin_top:number; margin_bottom:number; margin_left:number; margin_right:number; space_before:number; space_after:number; line_spacing:number; font_size:number; font_western:'Times New Roman'|'Arial'|'Calibri'; font_chinese:'宋体'|'微软雅黑'|'黑体'; new_page_per_exam:boolean; new_page_per_part:boolean }
export interface ExportRequest extends CompletionOptions { exam_ids:string[]; parts:Part[]; format:'txt'|'docx'|'pdf'|'source_pdf'; mode:'separate'|'merged'; allow_warnings:boolean; include_audio?:boolean; include_answers?:boolean; answer_mode?:'quick'|'detailed'; layout:Layout }
export interface Job { id:string; kind:'export'; status:'queued'|'running'|'completed'|'partial'|'failed'; completed:number; total:number; created_at:string; files:string[]; errors:{title:string;message:string}[]; warnings:string[]; download_file:string|null; error?:string; request?:ExportRequest }
export interface Catalogue { items:Exam[]; years:number[]; counts:Record<Level,number>; parts:Record<Part,string>; pdf:{available:boolean;engine:string|null}; sync?: { official_release_id:string|null; conflict_count:number; local_modified_count:number; official_exam_count:number } }
export interface PreviewOption { label:string; content:string }
export type PreviewLayoutBlock =
  | {kind:'notice';text:string;tone:'omitted'|'exact'|'practice'}
  | {kind:'image';src:string;alt:string}
  | {kind:'part_header';prefix:string;title:string;time:string}
  | {kind:'paragraph'|'subheading';text:string;indent?:boolean;fill?:boolean;bold?:boolean}
  | {kind:'question';number:string|number;text:string;options:PreviewOption[]}
  | {kind:'word_bank';columns:3;items:PreviewOption[]}
  | {kind:'statements';items:{number:string|number;content:string}[]}
export interface Preview { title:string; blocks:{kind:string;text:string}[]; layout_blocks:PreviewLayoutBlock[]; parts:Record<Part,PartQuality>; omissions:Omission[]; provenance:Provenance[] }
export interface PdfPage { number:number; width:number; height:number }
export interface PdfPreview { pages:PdfPage[] }
export interface CropRegion { page:number; bbox:[number,number,number,number] }

export type TaskCategory = 'export' | 'answer' | 'el_import' | 'speaklab_tts'
export type UnifiedTaskStatus = 'queued' | 'running' | 'ready' | 'paused' | 'completed' | 'partial' | 'failed' | 'cancelled'
export interface UnifiedTask {
  id: string
  category: TaskCategory
  title: string
  subtitle: string
  status: UnifiedTaskStatus
  stage: string
  completed: number
  total: number
  progress_pct: number
  created_at: string
  finished_at?: string | null
  error?: string | null
  errors: string[]
  download_url?: string | null
  route?: string | null
  can_cancel: boolean
  can_clear: boolean
}
export interface TaskCenterCounts {
  total: number
  active: number
  by_category: Record<TaskCategory, number>
}
export interface TaskCenterResponse {
  items: UnifiedTask[]
  counts: TaskCenterCounts
}
export interface ClearTasksResponse {
  cleared: number
  cleared_ids: string[]
}

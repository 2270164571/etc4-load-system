import { requestJson } from '../client'
import type {
  PracticeAttempt,
  PracticeExamSummary,
  PracticeMode,
  PracticeWorkspace,
  SubjectivePart,
} from '../practice-types'
import type { Part } from '../types'

const call = <T>(url: string, method = 'GET', body?: unknown, signal?: AbortSignal) =>
  requestJson<T>(url, { method, body, signal, fallbackError: '请求未完成，请检查填写的内容。' })

export const practiceApi = {
  summaryMap: () => call<Record<string, PracticeExamSummary>>('/api/practice/summary'),
  workspace: (examId: string, signal?: AbortSignal) =>
    call<PracticeWorkspace>(`/api/exams/${encodeURIComponent(examId)}/practice`, 'GET', undefined, signal),
  createAttempt: (examId: string, body: { mode: PracticeMode; selected_parts: Part[]; time_limit_seconds?: number | null }) =>
    call<PracticeAttempt>(`/api/exams/${encodeURIComponent(examId)}/practice/attempts`, 'POST', body),
  saveProgress: (
    examId: string,
    attemptId: string,
    body: Partial<Pick<PracticeAttempt, 'objective_answers' | 'flagged_questions' | 'eliminated_options' | 'subjective_answers' | 'elapsed_seconds' | 'part_durations' | 'last_active_part' | 'timeline_events' | 'answer_revealed' | 'revealed_parts'>>,
  ) => call<PracticeAttempt>(`/api/exams/${encodeURIComponent(examId)}/practice/attempts/${encodeURIComponent(attemptId)}`, 'PUT', body),
  submitAttempt: (
    examId: string,
    attemptId: string,
    body?: Partial<Pick<PracticeAttempt, 'objective_answers' | 'flagged_questions' | 'eliminated_options' | 'subjective_answers' | 'elapsed_seconds' | 'part_durations' | 'last_active_part' | 'timeline_events' | 'answer_revealed' | 'revealed_parts'>>,
  ) => call<PracticeAttempt>(`/api/exams/${encodeURIComponent(examId)}/practice/attempts/${encodeURIComponent(attemptId)}/submit`, 'POST', body),
  saveSelfEval: (
    examId: string,
    attemptId: string,
    body: { part: SubjectivePart; score: number | null; criteria_checks: Record<string, boolean>; notes: string },
  ) => call<PracticeAttempt>(`/api/exams/${encodeURIComponent(examId)}/practice/attempts/${encodeURIComponent(attemptId)}/self-eval`, 'POST', body),
  aiEval: (examId: string, attemptId: string, part: SubjectivePart) =>
    call<PracticeAttempt>(`/api/exams/${encodeURIComponent(examId)}/practice/attempts/${encodeURIComponent(attemptId)}/ai-eval`, 'POST', { part }),
  deleteAttempt: (examId: string, attemptId: string) =>
    call<{ deleted: boolean; attempt_id: string }>(`/api/exams/${encodeURIComponent(examId)}/practice/attempts/${encodeURIComponent(attemptId)}`, 'DELETE'),
}

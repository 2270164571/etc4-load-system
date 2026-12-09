import type { Level, ListeningAudio, Omission, Part, PreviewOption } from './types'

export type PracticeMode = 'mock' | 'free'
export type PracticeStatus = 'in_progress' | 'submitted'
export type SubjectivePart = 'writing' | 'translation'

export interface PracticeQuestionItem {
  number: number
  text: string
  options: PreviewOption[]
}

export interface PracticeParagraph {
  index: number
  label: string
  text: string
}

export interface PracticeListeningGroup {
  section: string
  title: string
  directions: string
  intro: string
  items: PracticeQuestionItem[]
}

export interface PracticeReadingCPassage {
  id: string
  label: string
  intro: string
  title: string
  paragraphs: PracticeParagraph[]
  questions: PracticeQuestionItem[]
}

export interface PracticeSections {
  writing: {
    part: 'writing'
    title: string
    available: boolean
    directions: string
    figures: { url: string; description: string }[]
    word_limit: { min: number | null; max: number | null; required_title_en: string | null; required_opening_en: string | null }
  }
  listening: {
    part: 'listening'
    title: string
    available: boolean
    omitted_note: string
    availability_notice?: { text: string; tone: string } | null
    audio: ListeningAudio | null
    groups: PracticeListeningGroup[]
    questions: PracticeQuestionItem[]
  }
  reading_a: {
    part: 'reading_a'
    title: string
    available: boolean
    directions: string
    paragraphs: PracticeParagraph[]
    word_bank: PreviewOption[]
    questions: PracticeQuestionItem[]
  }
  reading_b: {
    part: 'reading_b'
    title: string
    available: boolean
    directions: string
    passage_title: string
    paragraphs: PracticeParagraph[]
    labels: string[]
    questions: PracticeQuestionItem[]
  }
  reading_c: {
    part: 'reading_c'
    title: string
    available: boolean
    directions: string
    passages: PracticeReadingCPassage[]
  }
  translation: {
    part: 'translation'
    title: string
    available: boolean
    directions: string
    paragraphs: PracticeParagraph[]
  }
}

export interface PracticeStandardObjectiveAnswer {
  number: number
  part: Part
  answer: string
  word?: string
  explanation_zh: string
  evidence: { paragraph_index: number; quote: string; translation_zh: string }[]
  question_translation_zh?: string
}

export interface PracticeRubric {
  max_score: number
  cet_weight_score: number
  dimensions: { key: string; name: string; max_score: number; desc: string }[]
  bands: { band: string; summary: string }[]
}

export interface PracticeTimelineEvent {
  at: string
  event: string
  part?: Part
  detail?: string
}

export interface ObjectiveItemResult {
  number: number
  part: Part
  user_answer: string
  correct_answer: string | null
  is_correct: boolean | null
  status: 'correct' | 'wrong' | 'unanswered' | 'no_answer_key'
}

export interface ObjectivePartResult {
  total: number
  answered: number
  gradable: number
  ungraded: number
  correct: number
  wrong: number
  accuracy: number | null
  estimated_score: number | null
}

export interface ObjectiveResult {
  total_questions: number
  answered_count: number
  gradable_count: number
  ungraded_count: number
  correct_count: number
  wrong_count: number
  accuracy: number | null
  estimated_score: number | null
  per_part: Record<string, ObjectivePartResult>
  items: Record<string, ObjectiveItemResult>
}

export interface SelfEvaluation {
  score: number | null
  max_score: number
  band: string
  criteria_checks: Record<string, boolean>
  notes: string
  updated_at: string
}

export interface AiEvaluation {
  score: number
  max_score: number
  band: string
  summary_zh: string
  dimension_scores: { name: string; score: number; max_score: number; comment_zh: string }[]
  strengths: string[]
  improvements: string[]
  grammar_issues: { original: string; suggestion: string; reason_zh: string }[]
  polished_version: string
  model: string
  evaluated_at: string
}

export interface SubjectiveEvaluation {
  self_eval: SelfEvaluation | null
  ai_eval: AiEvaluation | null
}

export interface PracticeAttempt {
  id: string
  exam_id: string
  exam_title: string
  mode: PracticeMode
  selected_parts: Part[]
  status: PracticeStatus
  answer_revealed?: boolean
  revealed_parts?: Part[]
  started_at: string
  updated_at: string
  submitted_at: string | null
  elapsed_seconds: number
  time_limit_seconds: number | null
  part_durations: Record<string, number>
  last_active_part: Part
  timeline_events: PracticeTimelineEvent[]
  objective_answers: Record<string, string>
  flagged_questions: string[]
  eliminated_options: Record<string, string[]>
  subjective_answers: Record<SubjectivePart, { text: string; word_count: number }>
  objective_result: ObjectiveResult | null
  subjective_evaluations: Record<SubjectivePart, SubjectiveEvaluation>
}

export interface PracticeWorkspace {
  exam: {
    id: string
    title: string
    level: Level
    year: number
    month: number
    set_number: number
    audio: ListeningAudio | null
    omissions: Omission[]
  }
  sections: PracticeSections
  standard_answers: {
    objective: Record<string, PracticeStandardObjectiveAnswer>
    writing: {
      task_analysis?: Record<string, unknown>
      writing_plan?: Record<string, unknown>
      sample_essay?: { title_en: string | null; word_count: number; paragraphs: { paragraph_id: string; text_en: string; translation_zh: string }[] }
    } | null
    translation: {
      reference_translation?: { paragraph_index: number; text_en: string }[]
      sentence_analysis?: { sentence_id: string; sentence_en: string; translation_en?: string; translation_zh: string }[]
    } | null
  }
  rubrics: Record<SubjectivePart, PracticeRubric>
  attempts: PracticeAttempt[]
  summary: {
    total_attempts: number
    submitted_count: number
    in_progress_id: string | null
    best_objective_accuracy: number | null
    last_practiced_at: string | null
  }
}

export interface PracticeExamSummary {
  total_attempts: number
  submitted_count: number
  in_progress_id: string | null
  last_practiced_at: string | null
}

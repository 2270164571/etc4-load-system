import type { Part } from '../../../../api/types'
import type { PracticeAttempt, PracticeRubric, SubjectivePart } from '../../../../api/practice-types'
import { PART_LABELS } from './usePracticePage'

export const PART_CET_MAX: Record<Part, number> = {
  writing: 106.5,
  listening: 248.5,
  reading_a: 35.5,
  reading_b: 71.0,
  reading_c: 142.0,
  translation: 106.5,
}

export interface PartScoreSummary {
  part: Part
  label: string
  kind: 'objective' | 'subjective'
  status: 'graded' | 'partial' | 'no_answer' | 'ungraded'
  cetScore: number | null
  cetMaxScore: number
  badgeText: string
  detailText: string
}

export interface AttemptScoreSummary {
  totalScore: number | null
  maxPossibleScore: number
  hasAnyScore: boolean
  isPartial: boolean
  missingNotes: string[]
  parts: PartScoreSummary[]
}

function roundOne(val: number): number {
  return Math.round(val * 10) / 10
}

export function summarizeAttemptScores(
  attempt: PracticeAttempt,
  rubrics?: Partial<Record<SubjectivePart, PracticeRubric>>,
): AttemptScoreSummary {
  const parts: PartScoreSummary[] = []
  const missingNoAnswer: string[] = []
  const missingUngraded: string[] = []

  let totalScore = 0
  let maxPossibleScore = 0
  let hasAnyScore = false

  for (const part of attempt.selected_parts) {
    const label = PART_LABELS[part]

    if (part === 'writing' || part === 'translation') {
      const rubric = rubrics?.[part]
      const cetWeight = rubric?.cet_weight_score ?? PART_CET_MAX[part]
      const evalData = attempt.subjective_evaluations?.[part]
      const ai = evalData?.ai_eval
      const self = evalData?.self_eval

      maxPossibleScore = roundOne(maxPossibleScore + cetWeight)

      if (ai && typeof ai.score === 'number') {
        const maxRaw = ai.max_score || rubric?.max_score || 15
        const cet = roundOne((ai.score / maxRaw) * cetWeight)
        totalScore = roundOne(totalScore + cet)
        hasAnyScore = true
        parts.push({
          part,
          label,
          kind: 'subjective',
          status: 'graded',
          cetScore: cet,
          cetMaxScore: cetWeight,
          badgeText: `${cet}分`,
          detailText: `AI 批改 ${ai.score}/${maxRaw}`,
        })
      } else if (self && self.score !== null && self.score !== undefined) {
        const maxRaw = self.max_score || rubric?.max_score || 15
        const cet = roundOne((self.score / maxRaw) * cetWeight)
        totalScore = roundOne(totalScore + cet)
        hasAnyScore = true
        parts.push({
          part,
          label,
          kind: 'subjective',
          status: 'graded',
          cetScore: cet,
          cetMaxScore: cetWeight,
          badgeText: `${cet}分`,
          detailText: `自评 ${self.score}/${maxRaw}`,
        })
      } else {
        missingUngraded.push(label)
        parts.push({
          part,
          label,
          kind: 'subjective',
          status: 'ungraded',
          cetScore: null,
          cetMaxScore: cetWeight,
          badgeText: '无',
          detailText: '未批改（可自评或 AI 批改）',
        })
      }
      continue
    }

    const cetMax = PART_CET_MAX[part]
    maxPossibleScore = roundOne(maxPossibleScore + cetMax)
    const perPart = attempt.objective_result?.per_part?.[part]

    if (!perPart || perPart.gradable === 0 || perPart.estimated_score === null) {
      missingNoAnswer.push(label)
      parts.push({
        part,
        label,
        kind: 'objective',
        status: 'no_answer',
        cetScore: null,
        cetMaxScore: cetMax,
        badgeText: '无',
        detailText: perPart?.total ? `暂无答案（已存 ${perPart.answered}/${perPart.total} 题）` : '暂无标准答案',
      })
      continue
    }

    const cet = roundOne(perPart.estimated_score)
    totalScore = roundOne(totalScore + cet)
    hasAnyScore = true
    const isPartialPart = perPart.ungraded > 0
    if (isPartialPart) {
      missingNoAnswer.push(`${label}(部分)`)
    }

    const accPct = perPart.accuracy !== null ? `${Math.round(perPart.accuracy * 100)}%` : ''
    parts.push({
      part,
      label,
      kind: 'objective',
      status: isPartialPart ? 'partial' : 'graded',
      cetScore: cet,
      cetMaxScore: cetMax,
      badgeText: `${cet}分`,
      detailText: `${perPart.correct}/${perPart.gradable} 题${accPct ? ` · ${accPct}` : ''}${isPartialPart ? ` · ${perPart.ungraded}题无答案` : ''}`,
    })
  }

  const missingNotes: string[] = []
  if (missingNoAnswer.length) {
    missingNotes.push(`${missingNoAnswer.join('、')}暂无答案`)
  }
  if (missingUngraded.length) {
    missingNotes.push(`${missingUngraded.join('、')}未批改`)
  }

  return {
    totalScore: hasAnyScore ? totalScore : null,
    maxPossibleScore,
    hasAnyScore,
    isPartial: missingNotes.length > 0,
    missingNotes,
    parts,
  }
}

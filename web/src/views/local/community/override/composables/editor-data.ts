import type { Part } from '../../../../../api/types'
import type { ExamDocument, JsonObject, JsonValue, FieldChange } from '../types'

export const partNames: Record<Part, string> = {
  writing: '作文',
  listening: '听力',
  reading_a: '选词填空',
  reading_b: '段落匹配',
  reading_c: '仔细阅读',
  translation: '翻译',
}

export const partOrder: Part[] = ['writing', 'listening', 'reading_a', 'reading_b', 'reading_c', 'translation']

export const partPaths: Record<Part, string> = {
  writing: 'writing',
  listening: 'listening',
  reading_a: 'reading.section_a',
  reading_b: 'reading.section_b',
  reading_c: 'reading.section_c',
  translation: 'translation',
}

export function getPart(data: ExamDocument, part: Part): JsonValue | null {
  return (part.startsWith('reading_') ? data.reading?.['section_' + part.slice(-1)] : data[part]) ?? null
}

export function putPart(data: ExamDocument, part: Part, value: JsonValue) {
  if (part.startsWith('reading_')) {
    if (!data.reading) {
      data.reading = { part_prefix: 'Part III', part_title: 'Reading Comprehension', time_info: '(40 minutes)' }
    }
    data.reading['section_' + part.slice(-1)] = value
  } else {
    data[part] = value as JsonObject | null
  }
}

export function emptyPart(part: Part, level: string): JsonObject {
  const header = {
    part_prefix: part === 'writing' ? 'Part I' : part === 'listening' ? 'Part II' : 'Part IV',
    part_title: part === 'writing' ? 'Writing' : part === 'listening' ? 'Listening Comprehension' : 'Translation',
    time_info: part === 'listening' ? (level === 'cet6' ? '(30 minutes)' : '(25 minutes)') : '(30 minutes)',
    directions: '',
  }
  if (part === 'writing') return { ...header, figures: [] }
  if (part === 'translation') return { ...header, content: [] }
  if (part === 'listening') {
    return {
      ...header,
      omitted_note: '',
      section_a: { title: 'Section A', directions: '', questions: [] },
      section_b: { title: 'Section B', directions: '', questions: [] },
      section_c: { title: 'Section C', directions: '', questions: [] },
    }
  }
  const base = { title: 'Section ' + part.slice(-1).toUpperCase(), directions: '' }
  if (part === 'reading_a') return { ...base, paragraphs: [], blanks: [], word_bank: [] }
  if (part === 'reading_b') return { ...base, passage_title: '', paragraphs: [], statements: [] }
  return { ...base, passages: [] }
}

export function fieldDiff(before: JsonValue | undefined, after: JsonValue | undefined, path = ''): FieldChange[] {
  if (JSON.stringify(before) === JSON.stringify(after)) return []
  if (
    before &&
    after &&
    typeof before === 'object' &&
    typeof after === 'object' &&
    !Array.isArray(before) &&
    !Array.isArray(after)
  ) {
    return [...new Set([...Object.keys(before), ...Object.keys(after)])].flatMap(key =>
      fieldDiff(before[key], after[key], [path, key].filter(Boolean).join('.')),
    )
  }
  if (Array.isArray(before) && Array.isArray(after)) {
    return Array.from({ length: Math.max(before.length, after.length) }, (_, i) =>
      fieldDiff(before[i], after[i], `${path}.${i}`),
    ).flat()
  }
  return [{ path, before: before ?? null, after: after ?? null }]
}

export function displayValue(value: JsonValue) {
  return value === null ? '（无内容）' : typeof value === 'string' ? value : JSON.stringify(value, null, 2)
}

export function formatTime(value: string | null) {
  return value
    ? new Date(value).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
    : '尚无修改'
}

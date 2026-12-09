import type { CommunityPatchItem } from '../api/community-types'

export const PATCH_FIELD_LABELS: Record<string, string> = {
  part_prefix: '板块编号',
  part_title: '板块标题',
  time_info: '作答时间',
  directions: '题型要求',
  content: '正文内容',
  paragraphs: '文章段落',
  passage_title: '文章标题',
  title: '标题',
  intro: '导语',
  label: '标签',
  word_bank: '词库',
  statements: '匹配陈述',
  questions: '题目列表',
  text: '题干文本',
  options: '选项',
  number: '题号',
  figures: '作文图表',
  description: '描述',
  omitted_note: '省略说明',
  task_analysis: '审题要点',
  genre: '体裁',
  prompt_translation_zh: '题意译文',
  required_points_zh: '写作要点',
  sample_essay: '参考范文',
  title_en: '范文标题',
  word_count: '词数',
  text_en: '英文内容',
  translation_zh: '中文译文',
  reference_translation: '参考译文',
  sentence_analysis: '逐句解析',
  sentence_en: '英文原句',
  translation_en: '参考译文',
  passage_summary_zh: '篇目大意',
  summary_zh: '大意总结',
  answers: '参考答案',
  option_label: '参考选项',
  paragraph_label: '匹配段落',
  word: '词汇',
  meaning_in_context_zh: '语境词义',
  question_translation_zh: '题干译文',
  statement_translation_zh: '陈述译文',
  explanation_zh: '答案解析',
  context_reason_zh: '语境依据',
  evidence: '原文证据',
  quote: '原文引句',
  distractors: '干扰项辨析',
  reason_zh: '辨析说明',
  word_bank_analysis: '词库解析',
  part_of_speech: '词性',
  form: '词形',
  usage_zh: '用法说明',
  paragraph_analysis: '段落解析',
  options_analysis: '选项分析',
  paraphrase_matches: '同义替换',
  grammar: '语法线索',
}

export function patchVersionLabel(patch: Pick<CommunityPatchItem, 'base_version' | 'base_revision'>): string {
  return patch.base_version || (patch.base_revision ? `v${patch.base_revision}` : 'v0')
}

export function cleanPatchNote(patch: Pick<CommunityPatchItem, 'note' | 'changed_part_labels'>): string {
  const raw = (patch.note || '').trim()
  if (!raw) return ''
  if (/^(试卷补丁|答案补丁)[（(].*[)）]$/.test(raw)) return ''
  const joined = (patch.changed_part_labels || []).join('、')
  if (raw === joined) return ''
  return raw
}

export function formatPatchFieldValue(v: unknown): string {
  if (v === null || v === undefined || v === '') return '（空）'
  if (typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean') return String(v)
  if (Array.isArray(v)) {
    if (!v.length) return '（空列表）'
    return v.map((item, idx) => (typeof item === 'string' ? item : `${idx + 1}. ${formatPatchFieldValue(item)}`)).join('\n')
  }
  if (typeof v === 'object') {
    const entries = Object.entries(v as Record<string, unknown>).filter(
      ([, val]) => val !== undefined && val !== null && val !== '',
    )
    if (!entries.length) return '（空）'
    return entries.map(([k, val]) => `${PATCH_FIELD_LABELS[k] || k}：${formatPatchFieldValue(val)}`).join('\n')
  }
  return String(v)
}

export function formatPatchFieldPath(rawPath: string): string {
  const cleaned = rawPath.replace(/^(writing|listening|reading_[abc]|reading_c-\d+|translation)\.?/, '')
  if (!cleaned) return '整体内容'
  const parts = cleaned.split('.').filter(Boolean)
  const out: string[] = []
  for (const seg of parts) {
    const match = seg.match(/^([a-zA-Z0-9_]+)\[(\d+)\]$/)
    if (match) {
      const key = match[1]
      const idx = Number(match[2])
      if (key === 'options') {
        out.push(`选项 ${String.fromCharCode(65 + idx)}`)
      } else if (key === 'passages') {
        out.push(`第 ${idx + 1} 篇`)
      } else if (key === 'questions' || key === 'answers') {
        out.push(`第 ${idx + 1} 题`)
      } else if (key === 'paragraphs') {
        out.push(`第 ${idx + 1} 段`)
      } else if (key === 'word_bank') {
        out.push(`词库 ${String.fromCharCode(65 + idx)}`)
      } else {
        out.push(`${PATCH_FIELD_LABELS[key] || key} #${idx + 1}`)
      }
    } else {
      out.push(PATCH_FIELD_LABELS[seg] || seg)
    }
  }
  return out.join(' › ')
}

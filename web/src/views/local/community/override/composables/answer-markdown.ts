import type {
  AnswerContent,
  AnswerMaterial,
  AnswerResult,
  Evidence,
  QuestionAnswer,
  SentenceAnalysis,
} from '../../../../../api/answer-types'

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

function resolveContent(result: AnswerResult | null): AnswerContent | null {
  if (!result) return null
  if (result.passages?.length && !result.answers?.length) {
    return result.passages[0]
  }
  return result
}

function answerKeyValue(part: AnswerMaterial['part'], item: QuestionAnswer): string {
  if (part === 'reading_a') {
    const label = item.option_label || ''
    const word = item.word || ''
    if (label && word) return `${label}) ${word}`
    return label || word
  }
  if (part === 'reading_b') {
    return item.paragraph_label || item.option_label || ''
  }
  return item.option_label || ''
}

export function serializeAnswerMarkdown(unit: AnswerMaterial, result: AnswerResult | null): string {
  const content = resolveContent(result)
  const blocks: string[] = [`# ${unit.title} · 答案解析`]

  if (unit.part === 'writing') {
    const ta = content?.task_analysis
    blocks.push('## 审题要点')
    const metaLines: string[] = []
    metaLines.push(`- 体裁：${ta?.genre || ''}`)
    metaLines.push(`- 题意译文：${ta?.prompt_translation_zh || ''}`)
    for (const pt of ta?.required_points_zh || []) {
      metaLines.push(`- 必写要点：${pt}`)
    }
    blocks.push(metaLines.join('\n'))

    const plan = content?.writing_plan
    blocks.push('## 写作提纲')
    const planLines: string[] = [`- 中心观点：${plan?.central_view_zh || ''}`]
    for (const seg of plan?.paragraph_outline || []) {
      const pts = seg.key_points_zh?.length ? `（要点：${seg.key_points_zh.join('；')}）` : ''
      planLines.push(`- [${seg.paragraph_id}] ${seg.purpose_zh}${pts}`)
    }
    blocks.push(planLines.join('\n'))

    const essay = content?.sample_essay
    blocks.push('## 参考范文')
    blocks.push(`- 范文标题：${essay?.title_en || ''}`)
    const paras = essay?.paragraphs || []
    if (paras.length) {
      paras.forEach((p, idx) => {
        blocks.push(`### 段落 ${p.paragraph_id || `P${idx + 1}`}`)
        if (p.text_en) blocks.push(p.text_en)
        if (p.translation_zh) blocks.push(`> 译文：${p.translation_zh}`)
      })
    } else {
      blocks.push('### 段落 P1\n（请填写英文范文段落）\n\n> 译文：（请填写对应中文译文）')
    }
    return blocks.join('\n\n') + '\n'
  }

  if (unit.part === 'translation') {
    blocks.push('## 参考译文')
    const refs = content?.reference_translation || []
    if (refs.length) {
      refs.forEach((r, idx) => {
        blocks.push(`### 第 ${idx + 1} 段`)
        blocks.push(r.text_en || '')
      })
    } else {
      const count = Math.max(1, unit.paragraphs.length)
      for (let i = 0; i < count; i++) {
        blocks.push(`### 第 ${i + 1} 段`)
        blocks.push('')
      }
    }

    const sentences = content?.sentence_analysis || []
    if (sentences.length) {
      blocks.push('## 逐句解析')
      sentences.forEach((s, idx) => {
        const sid = s.sentence_id || `s${idx + 1}`
        const lines: string[] = [`### 句子 ${sid}`]
        if (s.translation_zh) lines.push(`- 原文：${s.translation_zh}`)
        lines.push(`- 译文：${s.translation_en || s.sentence_en || ''}`)
        if (s.main_clause_en) lines.push(`- 主干：${s.main_clause_en}`)
        for (const note of s.translation_notes || []) {
          const left = note.source_expression_zh || note.expression_en || note.text || ''
          const right = note.translation_en || note.note_zh || note.explanation_zh || note.meaning_zh || ''
          if (left || right) lines.push(`- 翻译要点：${left}${left && right ? ' => ' : ''}${right}`)
        }
        blocks.push(lines.join('\n'))
      })
    }
    return blocks.join('\n\n') + '\n'
  }

  // reading_a / reading_b / reading_c
  blocks.push('## 篇目大意')
  blocks.push(content?.passage_summary_zh || content?.summary_zh || '')

  blocks.push('## 题目答案与解析')
  const existingMap = new Map<number, QuestionAnswer>()
  for (const a of content?.answers || []) {
    existingMap.set(Number(a.number), a)
  }
  const orderedNums: number[] = unit.questions.length
    ? unit.questions.map(q => q.number)
    : Array.from(existingMap.keys()).sort((a, b) => a - b)

  for (const num of orderedNums) {
    const item = existingMap.get(num)
    const lines: string[] = [`### 第 ${num} 题`]
    lines.push(`- 答案：${item ? answerKeyValue(unit.part, item) : ''}`)
    if (unit.part === 'reading_a') {
      if (item?.meaning_in_context_zh) lines.push(`- 语境词义：${item.meaning_in_context_zh}`)
      if (item?.grammar?.required_part_of_speech || item?.grammar?.reason_zh) {
        lines.push(`- 语法线索：${[item.grammar.required_part_of_speech, item.grammar.required_form, item.grammar.reason_zh].filter(Boolean).join(' · ')}`)
      }
      lines.push(`- 解析：${item?.context_reason_zh || item?.explanation_zh || ''}`)
    } else {
      const qTrans = item?.question_translation_zh || item?.statement_translation_zh || ''
      lines.push(`- 题干翻译：${qTrans}`)
      lines.push(`- 解析：${item?.explanation_zh || item?.context_reason_zh || ''}`)
    }
    for (const ev of item?.evidence || []) {
      const quote = (ev.quote || '').trim()
      const zh = (ev.translation_zh || '').trim()
      if (quote || zh) {
        const pTag = Number.isInteger(ev.paragraph_index) ? `[P${ev.paragraph_index + 1}] ` : ''
        lines.push(`- 依据：${pTag}${quote}${zh ? ` | ${zh}` : ''}`)
      }
    }
    for (const d of item?.distractors || []) {
      const tag = d.option_label || d.paragraph_label || d.word || ''
      if (tag || d.reason_zh) {
        lines.push(`- 干扰项：${tag ? `${tag}) ` : ''}${d.reason_zh || ''}`)
      }
    }
    blocks.push(lines.join('\n'))
  }

  return blocks.join('\n\n') + '\n'
}

interface ParsedSection {
  title: string
  body: string
}

function splitSections(markdown: string, level: 2 | 3): ParsedSection[] {
  const prefix = `${'#'.repeat(level)} `
  const lines = markdown.replace(/\r\n/g, '\n').split('\n')
  const sections: ParsedSection[] = []
  let currentTitle = ''
  let buf: string[] = []
  let started = false
  for (const line of lines) {
    if (line.startsWith(prefix) && !line.startsWith(`${'#'.repeat(level + 1)} `)) {
      if (started) sections.push({ title: currentTitle, body: buf.join('\n').trim() })
      currentTitle = line.slice(prefix.length).trim()
      buf = []
      started = true
    } else if (started) {
      buf.push(line)
    }
  }
  if (started) sections.push({ title: currentTitle, body: buf.join('\n').trim() })
  return sections
}

function countWords(text: string): number {
  const matches = text.trim().match(/[A-Za-z0-9'-]+/g)
  return matches ? matches.length : 0
}

export interface ParsedAnswerResult {
  value: AnswerResult
  errors: string[]
}

export function parseAnswerMarkdown(
  examId: string,
  unit: AnswerMaterial,
  markdown: string,
  baseResult: AnswerResult | null,
): ParsedAnswerResult {
  const errors: string[] = []
  const result: AnswerResult = baseResult
    ? clone(baseResult)
    : {
        schema_version: '1.0',
        exam_id: examId,
        part: unit.part,
        answer_source: 'user_edit',
        review_status: 'reviewed',
      }
  result.exam_id = examId
  result.part = unit.part
  result.answer_source = 'user_edit'
  result.review_status = 'reviewed'

  const h2 = splitSections(markdown, 2)
  const findH2 = (names: string[]) =>
    h2.find(sec => names.some(n => sec.title === n || sec.title.includes(n)))

  if (unit.part === 'writing') {
    const taskSec = findH2(['审题要点'])
    if (taskSec) {
      const ta = result.task_analysis ? clone(result.task_analysis) : {}
      const points: string[] = []
      for (const rawLine of taskSec.body.split('\n')) {
        const line = rawLine.trim()
        const m = line.match(/^[-*]\s*([^:：]+)[:：]\s*(.*)$/)
        if (!m) continue
        const key = m[1].trim()
        const val = m[2].trim()
        if (key === '体裁') ta.genre = val
        else if (key === '题意译文') ta.prompt_translation_zh = val
        else if (key === '必写要点' && val) points.push(val)
      }
      if (points.length) ta.required_points_zh = points
      result.task_analysis = ta
    }

    const planSec = findH2(['写作提纲'])
    if (planSec) {
      const plan = result.writing_plan ? clone(result.writing_plan) : { central_view_zh: '', paragraph_outline: [] }
      const outlines: { paragraph_id: string; purpose_zh: string; key_points_zh: string[] }[] = []
      for (const rawLine of planSec.body.split('\n')) {
        const line = rawLine.trim()
        const mCentral = line.match(/^[-*]\s*中心观点[:：]\s*(.*)$/)
        if (mCentral) {
          plan.central_view_zh = mCentral[1].trim()
          continue
        }
        const mSeg = line.match(/^[-*]\s*\[([^\]]+)\]\s*(.*)$/)
        if (mSeg) {
          const pid = mSeg[1].trim()
          const rest = mSeg[2].trim()
          const mPts = rest.match(/^(.*?)（要点[:：](.*)）$/)
          if (mPts) {
            outlines.push({
              paragraph_id: pid,
              purpose_zh: mPts[1].trim(),
              key_points_zh: mPts[2].split(/[;；]/).map(s => s.trim()).filter(Boolean),
            })
          } else {
            outlines.push({ paragraph_id: pid, purpose_zh: rest, key_points_zh: [] })
          }
        }
      }
      if (outlines.length) plan.paragraph_outline = outlines
      result.writing_plan = plan
    }

    const essaySec = findH2(['参考范文'])
    if (essaySec) {
      const titleMatch = essaySec.body.match(/^[ \t]*[-*][ \t]*范文标题[:：][ \t]*(.*)$/m)
      const h3 = splitSections(essaySec.body, 3)
      const paragraphs: { paragraph_id: string; text_en: string; translation_zh: string }[] = []
      h3.forEach((sec, idx) => {
        const idMatch = sec.title.match(/段落\s*(.+)/)
        const pid = (idMatch ? idMatch[1].trim() : `P${idx + 1}`) || `P${idx + 1}`
        const enLines: string[] = []
        const zhLines: string[] = []
        for (const raw of sec.body.split('\n')) {
          const trimmed = raw.trim()
          const mZh = trimmed.match(/^>\s*(?:译文[:：]\s*)?(.*)$/)
          if (mZh) {
            if (mZh[1].trim()) zhLines.push(mZh[1].trim())
          } else if (trimmed) {
            enLines.push(trimmed)
          }
        }
        const textEn = enLines.join('\n').trim()
        if (textEn) {
          paragraphs.push({
            paragraph_id: pid,
            text_en: textEn,
            translation_zh: zhLines.join(' ').trim(),
          })
        }
      })
      if (!paragraphs.length) {
        errors.push('参考范文至少需要包含一个英文段落（使用 ### 段落 P1 标记）')
      }
      const totalWords = paragraphs.reduce((acc, p) => acc + countWords(p.text_en), 0)
      result.sample_essay = {
        title_en: titleMatch ? titleMatch[1].trim() || null : result.sample_essay?.title_en ?? null,
        word_count: totalWords,
        paragraphs,
      }
    }
    return { value: result, errors }
  }

  if (unit.part === 'translation') {
    const refSec = findH2(['参考译文'])
    if (refSec) {
      const h3 = splitSections(refSec.body, 3)
      const refs: { paragraph_index: number; text_en: string }[] = []
      if (h3.length) {
        h3.forEach((sec, idx) => {
          const txt = sec.body.trim()
          if (txt) refs.push({ paragraph_index: idx, text_en: txt })
        })
      } else if (refSec.body.trim()) {
        refSec.body
          .split(/\n{2,}/)
          .map(s => s.trim())
          .filter(Boolean)
          .forEach((txt, idx) => refs.push({ paragraph_index: idx, text_en: txt }))
      }
      if (!refs.length) errors.push('参考译文内容为空，请填写至少一段英文译文')
      result.reference_translation = refs
    }

    const sentSec = findH2(['逐句解析'])
    if (sentSec) {
      const existingById = new Map<string, SentenceAnalysis>()
      for (const s of result.sentence_analysis || []) {
        existingById.set(s.sentence_id, s)
      }
      const parsed: SentenceAnalysis[] = []
      const h3 = splitSections(sentSec.body, 3)
      h3.forEach((sec, idx) => {
        const sid = sec.title.replace(/^句子\s*/, '').trim() || `s${idx + 1}`
        const baseSent = existingById.get(sid)
        const next: SentenceAnalysis = baseSent
          ? clone(baseSent)
          : { sentence_id: sid, sentence_en: '', translation_en: '', translation_zh: '' }
        const tNotes: { source_expression_zh?: string; translation_en?: string; note_zh?: string }[] = []
        for (const rawLine of sec.body.split('\n')) {
          const m = rawLine.trim().match(/^[-*]\s*([^:：]+)[:：]\s*(.*)$/)
          if (!m) continue
          const key = m[1].trim()
          const val = m[2].trim()
          if (key === '原文') next.translation_zh = val
          else if (key === '译文') {
            next.translation_en = val
            next.sentence_en = val
          } else if (key === '主干') next.main_clause_en = val
          else if (key === '翻译要点' && val) {
            const parts = val.split(/\s*=>\s*/)
            if (parts.length >= 2) {
              tNotes.push({ source_expression_zh: parts[0].trim(), translation_en: parts.slice(1).join(' => ').trim() })
            } else {
              tNotes.push({ note_zh: val })
            }
          }
        }
        if (tNotes.length) next.translation_notes = tNotes
        parsed.push(next)
      })
      if (parsed.length) result.sentence_analysis = parsed
    }
    return { value: result, errors }
  }

  // reading_a / reading_b / reading_c
  const target: AnswerContent = result.passages?.length && !result.answers?.length ? result.passages[0] : result
  const sumSec = findH2(['篇目大意'])
  if (sumSec) {
    target.passage_summary_zh = sumSec.body.trim()
  }

  const ansSec = findH2(['题目答案与解析', '答案与解析', '题目'])
  if (ansSec) {
    const existingMap = new Map<number, QuestionAnswer>()
    for (const a of target.answers || []) {
      existingMap.set(Number(a.number), a)
    }
    const h3 = splitSections(ansSec.body, 3)
    const parsedAnswers: QuestionAnswer[] = []
    for (const sec of h3) {
      const mNum = sec.title.match(/(\d+)/)
      if (!mNum) {
        errors.push(`无法识别题号标题：「### ${sec.title}」，请使用「### 第 46 题」格式`)
        continue
      }
      const num = Number(mNum[1])
      const baseItem = existingMap.get(num)
      const item: QuestionAnswer = baseItem ? clone(baseItem) : { number: num }
      item.number = num

      const evidences: Evidence[] = []
      const distractors: { option_label?: string; word?: string; paragraph_label?: string; reason_zh: string }[] = []
      let currentKey = ''

      for (const rawLine of sec.body.split('\n')) {
        const line = rawLine.trim()
        if (!line) continue
        const m = line.match(/^[-*]\s*([^:：]+)[:：]\s*(.*)$/)
        if (m) {
          const key = m[1].trim()
          const val = m[2].trim()
          currentKey = key
          if (key === '答案') {
            if (unit.part === 'reading_a') {
              const mw = val.match(/^([A-O])[).、\s]+(.+)$/i)
              if (mw) {
                item.option_label = mw[1].toUpperCase()
                item.word = mw[2].trim()
              } else if (/^[A-O]$/i.test(val)) {
                item.option_label = val.toUpperCase()
              } else if (val) {
                item.word = val
              } else {
                item.option_label = null
              }
            } else if (unit.part === 'reading_b') {
              const pLabel = val.replace(/[^A-Z]/gi, '').toUpperCase()
              item.paragraph_label = pLabel || null
            } else {
              const oLabel = val.replace(/[^A-D]/gi, '').toUpperCase()
              item.option_label = oLabel || null
            }
          } else if (key === '语境词义') {
            item.meaning_in_context_zh = val
          } else if (key === '题干翻译') {
            if (unit.part === 'reading_b') item.statement_translation_zh = val
            else item.question_translation_zh = val
          } else if (key === '解析') {
            if (unit.part === 'reading_a') item.context_reason_zh = val
            else item.explanation_zh = val
          } else if (key === '依据' && val) {
            let paragraphIndex = 0
            let rest = val
            const pMatch = rest.match(/^\[P(\d+)\]\s*(.*)$/i)
            if (pMatch) {
              paragraphIndex = Math.max(0, Number(pMatch[1]) - 1)
              rest = pMatch[2].trim()
            }
            const [quote, ...zhRest] = rest.split('|')
            evidences.push({
              paragraph_index: paragraphIndex,
              quote: quote.trim(),
              translation_zh: zhRest.join('|').trim(),
            })
          } else if (key === '干扰项' && val) {
            const dm = val.match(/^([A-Za-z0-9]+)[).、]\s*(.*)$/)
            if (dm) {
              const tag = dm[1].trim().toUpperCase()
              if (unit.part === 'reading_b') distractors.push({ paragraph_label: tag, reason_zh: dm[2].trim() })
              else distractors.push({ option_label: tag, reason_zh: dm[2].trim() })
            } else {
              distractors.push({ reason_zh: val })
            }
          }
        } else if (currentKey === '解析') {
          if (unit.part === 'reading_a') {
            item.context_reason_zh = item.context_reason_zh ? `${item.context_reason_zh}\n${line}` : line
          } else {
            item.explanation_zh = item.explanation_zh ? `${item.explanation_zh}\n${line}` : line
          }
        }
      }

      if (evidences.length) item.evidence = evidences
      if (distractors.length) item.distractors = distractors
      parsedAnswers.push(item)
    }

    if (parsedAnswers.length) {
      target.answers = parsedAnswers
    } else if (h3.length === 0) {
      errors.push('未检测到题目答案段落，请使用「### 第 46 题」格式分题编写')
    }
  }

  return { value: result, errors }
}

export interface AnswerTextSelection {
  unitId: string
  part: AnswerMaterial['part']
  unitTitle: string
  text: string
  lineStart: number
  lineEnd: number
  questionNo: string
}

export function extractAnswerSelection(
  textarea: HTMLTextAreaElement,
  unit: AnswerMaterial,
): AnswerTextSelection | null {
  const start = textarea.selectionStart ?? 0
  const end = textarea.selectionEnd ?? 0
  if (end <= start) return null
  const value = textarea.value
  const selected = value.slice(start, end).trim()
  if (!selected) return null

  const before = value.slice(0, start)
  const lineStart = before.split('\n').length
  const lineEnd = value.slice(0, end).split('\n').length

  let questionNo = ''
  const direct = selected.match(/第\s*(\d{1,2})\s*题/) || selected.match(/^\s*(\d{1,2})[.、\s]/)
  if (direct) {
    questionNo = direct[1]
  } else {
    const lines = before.split('\n')
    for (let i = lines.length - 1; i >= 0; i--) {
      const m = lines[i].match(/^###\s*第\s*(\d{1,2})\s*题/)
      if (m) {
        questionNo = m[1]
        break
      }
      if (/^##\s/.test(lines[i])) break
    }
  }

  return {
    unitId: unit.id,
    part: unit.part,
    unitTitle: unit.title,
    text: selected.slice(0, 600),
    lineStart,
    lineEnd,
    questionNo,
  }
}

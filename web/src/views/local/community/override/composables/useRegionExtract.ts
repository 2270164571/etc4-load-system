import { ref, watch } from 'vue'
import type { CropRegion, Part } from '../../../../../api/types'
import type { RegionExtractResult } from '../../../../../api/community-types'
import { communityApi } from '../../../../../api/modules/community'
import { showError } from '../../../../../composables/useFeedbackPopup'
import type { JsonValue } from '../types'
import { object, array, string } from './markdown-model'

function normalizeRawMarkdown(rawText: string): string {
  const cleaned = rawText
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .map(line => line.trimEnd())
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
  return cleaned
}

function formatOptions(value: JsonValue | undefined): string {
  const lines = array(value)
    .map(item => {
      const row = object(item)
      const label = string(row.label).trim()
      const content = string(row.content).trim()
      return label || content ? `- ${label}) ${content}` : ''
    })
    .filter(Boolean)
  return lines.join('\n')
}

function formatQuestions(value: JsonValue | undefined): string[] {
  const blocks: string[] = []
  array(value).forEach(item => {
    const row = object(item)
    const num = string(row.number).trim()
    const text = string(row.text).trim()
    const opts = formatOptions(row.options)
    if (num || text) blocks.push(`${num}. ${text}`.trim())
    if (opts) blocks.push(opts)
  })
  return blocks
}

function formatParagraphs(value: JsonValue | undefined): string[] {
  return array(value).map(v => string(v).trim()).filter(Boolean)
}

function serializeRegionMarkdown(part: Part, value: JsonValue | null, rawText: string): string {
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    const data = object(value)
    const directions = string(data.directions).trim()

    if (part === 'writing') {
      const blocks: string[] = []
      if (directions) blocks.push(directions)
      const figs = array(data.figures)
        .map(item => {
          const row = object(item)
          const path = string(row.image_path).trim()
          if (!path) return ''
          return `![${string(row.description).replace(/]/g, '\\]')}](<${path}>)`
        })
        .filter(Boolean)
      if (figs.length) {
        if (blocks.length) blocks.push('## 作文图像')
        blocks.push(...figs)
      }
      if (blocks.length) return blocks.join('\n\n')
    } else if (part === 'translation') {
      const paras = formatParagraphs(data.content)
      if (directions && paras.length) {
        return ['## 作答要求', directions, '## 翻译正文', ...paras].join('\n\n')
      }
      if (paras.length) return paras.join('\n\n')
      if (directions) return directions
    } else if (part === 'reading_a') {
      const paras = formatParagraphs(data.paragraphs)
      const bank = formatOptions(data.word_bank)
      const sections: { title: string; body: string[] }[] = []
      if (directions) sections.push({ title: '作答要求', body: [directions] })
      if (paras.length) sections.push({ title: '阅读正文', body: paras })
      if (bank) sections.push({ title: '词库', body: [bank] })
      if (sections.length === 1) return sections[0].body.join('\n\n')
      if (sections.length > 1) return sections.flatMap(s => [`## ${s.title}`, ...s.body]).join('\n\n')
    } else if (part === 'reading_b') {
      const title = string(data.passage_title).trim()
      const paras = array(data.paragraphs)
        .map(item => {
          const row = object(item)
          const label = string(row.label).trim()
          const content = string(row.content).trim()
          return label || content ? `[${label}] ${content}`.trim() : ''
        })
        .filter(Boolean)
      const stmts = array(data.statements)
        .map(item => {
          const row = object(item)
          const num = string(row.number).trim()
          const content = string(row.content).trim()
          return num || content ? `${num}. ${content}`.trim() : ''
        })
        .filter(Boolean)
      const sections: { title: string; body: string[] }[] = []
      if (directions) sections.push({ title: '作答要求', body: [directions] })
      if (title) sections.push({ title: '文章标题', body: [title] })
      if (paras.length) sections.push({ title: '阅读正文', body: paras })
      if (stmts.length) sections.push({ title: '匹配题目', body: stmts })
      if (sections.length === 1) return sections[0].body.join('\n\n')
      if (sections.length > 1) return sections.flatMap(s => [`## ${s.title}`, ...s.body]).join('\n\n')
    } else if (part === 'reading_c') {
      const passages = array(data.passages)
        .map((item, idx) => {
          const row = object(item)
          const label = string(row.label).trim() || `Passage ${idx === 0 ? 'One' : 'Two'}`
          const intro = string(row.intro).trim()
          const title = string(row.title).trim()
          const paras = formatParagraphs(row.paragraphs)
          const qs = formatQuestions(row.questions)
          const pieces: { title?: string; body: string[] }[] = []
          if (intro) pieces.push({ body: [intro] })
          if (title) pieces.push({ title: '文章标题', body: [title] })
          if (paras.length) pieces.push({ title: '阅读正文', body: paras })
          if (qs.length) pieces.push({ title: '题目', body: qs })
          return { label, pieces }
        })
        .filter(p => p.pieces.length > 0)

      if (!directions && passages.length === 1 && passages[0].pieces.length === 1) {
        return passages[0].pieces[0].body.join('\n\n')
      }
      const blocks: string[] = []
      if (directions) blocks.push('## 作答要求', directions)
      passages.forEach(p => {
        if (passages.length > 1 || directions || p.pieces.length > 1) blocks.push(`## ${p.label}`)
        p.pieces.forEach(piece => {
          if (piece.title) blocks.push(`### ${piece.title}`)
          blocks.push(...piece.body)
        })
      })
      if (blocks.length) return blocks.join('\n\n')
    } else {
      const omitted = string(data.omitted_note).trim()
      const secEntries = ['a', 'b', 'c']
        .map(suffix => {
          const rawSec = data[`section_${suffix}`]
          if (!rawSec) return null
          const sec = object(rawSec)
          const secDir = string(sec.directions).trim()
          const groups = array(sec.questions)
            .map((item, idx) => {
              const row = object(item)
              const intro = string(row.intro).trim()
              const qs = formatQuestions(row.items)
              return { idx, intro, qs }
            })
            .filter(g => g.intro || g.qs.length > 0)
          if (!secDir && !groups.length) return null
          return { title: `Section ${suffix.toUpperCase()}`, secDir, groups }
        })
        .filter((s): s is NonNullable<typeof s> => s !== null)

      if (!directions && !omitted && secEntries.length === 1 && !secEntries[0].secDir && secEntries[0].groups.length === 1 && !secEntries[0].groups[0].intro) {
        return secEntries[0].groups[0].qs.join('\n\n')
      }
      const blocks: string[] = []
      if (directions) blocks.push('## 作答要求', directions)
      if (omitted) blocks.push('## 原卷说明', omitted)
      secEntries.forEach(sec => {
        blocks.push(`## ${sec.title}`)
        if (sec.secDir) blocks.push(sec.secDir)
        sec.groups.forEach(g => {
          blocks.push(`### 题组 ${g.idx + 1}`)
          if (g.intro) blocks.push(g.intro)
          blocks.push(...g.qs)
        })
      })
      if (blocks.length) return blocks.join('\n\n')
    }
  }
  return normalizeRawMarkdown(rawText)
}

async function copyTextToClipboard(text: string): Promise<boolean> {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      return true
    } catch {
      /* Fallback to execCommand below */
    }
  }
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.opacity = '0'
  textarea.style.pointerEvents = 'none'
  document.body.appendChild(textarea)
  textarea.select()
  let ok = false
  try {
    ok = document.execCommand('copy')
  } finally {
    document.body.removeChild(textarea)
  }
  return ok
}

export function useRegionExtract(getExamId: () => string | null, getPart: () => Part) {
  const active = ref(false)
  const regions = ref<CropRegion[]>([])
  const strategy = ref<'rapidocr' | 'pymupdf' | 'auto' | 'marker'>('rapidocr')
  const busy = ref(false)
  const error = ref('')
  const copied = ref(false)
  const result = ref<(RegionExtractResult & { markdown: string }) | null>(null)
  let copiedTimer: ReturnType<typeof setTimeout> | undefined

  watch(error, msg => {
    if (!msg) return
    showError('截图提取提示', msg)
    error.value = ''
  })

  function resetCopied() {
    if (copiedTimer) clearTimeout(copiedTimer)
    copied.value = false
  }

  function open() {
    active.value = true
    error.value = ''
  }
  function close() {
    active.value = false
    regions.value = []
    result.value = null
    error.value = ''
    resetCopied()
  }
  function addRegion(region: CropRegion) {
    regions.value = [...regions.value, region]
    error.value = ''
  }
  function removeRegion(index: number) {
    regions.value = regions.value.filter((_, i) => i !== index)
  }
  function clearRegions() {
    regions.value = []
    result.value = null
    error.value = ''
    resetCopied()
  }
  function clearResult() {
    result.value = null
    error.value = ''
    resetCopied()
  }

  async function copyMarkdown() {
    const text = result.value?.markdown?.trim()
    if (!text) return
    const ok = await copyTextToClipboard(text)
    if (!ok) {
      error.value = '复制失败，请手动选中下方 Markdown 文本按 Ctrl+C 复制'
      return
    }
    resetCopied()
    copied.value = true
    copiedTimer = setTimeout(() => {
      copied.value = false
    }, 2000)
  }

  async function run() {
    const examId = getExamId()
    if (!examId || !regions.value.length || busy.value) return
    busy.value = true
    error.value = ''
    resetCopied()
    try {
      const part = getPart()
      const response = await communityApi.extractOverrideRegions(examId, {
        part,
        regions: regions.value,
        strategy: strategy.value,
      })
      const markdown = serializeRegionMarkdown(part, (response.data as unknown as JsonValue) ?? null, response.raw_text || '')
      result.value = { ...response, markdown }
    } catch (issue) {
      error.value = (issue as Error).message
    } finally {
      busy.value = false
    }
  }

  watch(
    () => [getExamId(), getPart()] as const,
    () => {
      if (active.value) {
        regions.value = []
        result.value = null
        error.value = ''
        resetCopied()
      }
    },
  )

  return {
    active,
    regions,
    strategy,
    busy,
    error,
    copied,
    result,
    open,
    close,
    addRegion,
    removeRegion,
    clearRegions,
    clearResult,
    copyMarkdown,
    run,
  }
}

import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import type { Part } from '../../../../../api/types'
import type { MarkdownResult } from '../composables/markdown-model'

export interface EditorTextSelection {
  part: Part
  text: string
  lineStart: number
  lineEnd: number
  paragraphLabel: string
  questionNo: string
}

export function useMarkdownEditor(
  getText: () => string,
  getAnalysis: () => MarkdownResult,
  getPart: () => Part,
) {
  const input = ref<HTMLTextAreaElement | null>(null)
  const gutter = ref<HTMLElement | null>(null)
  const mirror = ref<HTMLElement | null>(null)
  const widths = ref(300)
  const heights = ref<number[]>([])
  const lines = computed(() => getText().split('\n'))
  const markers = computed(() => new Map(getAnalysis().paragraphs.map(paragraph => [paragraph.line, paragraph])))
  let observer: ResizeObserver | undefined

  function syncScroll() {
    if (input.value && gutter.value) gutter.value.scrollTop = input.value.scrollTop
  }

  async function measure() {
    await nextTick()
    const element = input.value
    if (!element) return
    const style = getComputedStyle(element)
    widths.value = Math.max(1, element.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight))
    await nextTick()
    if (!mirror.value) return
    heights.value = [...mirror.value.children].map(line => Math.max(22, line.getBoundingClientRect().height))
    syncScroll()
  }

  function select(start: number, end: number) {
    const element = input.value
    if (!element) return
    element.focus({ preventScroll: true })
    element.setSelectionRange(start, end)
    const line = getText().slice(0, start).split('\n').length - 1
    const top = heights.value.slice(0, line).reduce((sum, height) => sum + height, 14)
    element.scrollTop = Math.max(0, top - element.clientHeight * 0.35)
    syncScroll()
  }

  function focusField(path: string, line?: number) {
    if (line) {
      const start = lines.value.slice(0, line - 1).reduce((sum, l) => sum + l.length + 1, 0)
      select(start, start + (lines.value[line - 1]?.length || 0))
      return
    }
    const span = getAnalysis().spans.find(s => s.path === path) || getAnalysis().spans.find(s => s.path.startsWith(path + '.'))
    select(span?.start || 0, span?.end || 0)
  }

  function detectQuestionNo(selectedText: string, lineStart: number): string {
    const inlineMatch = selectedText.match(/(?:^|\n|\b)([1-9]|[1-4]\d|5[0-5])(?=[.)]|\s|$)/)
    if (inlineMatch) return inlineMatch[1]
    const allLines = lines.value
    for (let idx = Math.min(lineStart - 1, allLines.length - 1); idx >= 0; idx--) {
      const line = allLines[idx].trim()
      if (/^#{1,3}\s+/.test(line)) break
      const qMatch = /^([1-9]|[1-4]\d|5[0-5])[.)]\s*/.exec(line)
      if (qMatch) return qMatch[1]
    }
    return ''
  }

  function detectParagraphLabel(lineStart: number): string {
    let best = ''
    let bestLine = -1
    for (const [line, marker] of markers.value.entries()) {
      if (line <= lineStart && line > bestLine) {
        bestLine = line
        best = marker.label
      }
    }
    return best
  }

  function getSelection(): EditorTextSelection | null {
    const element = input.value
    if (!element) return null
    const start = element.selectionStart ?? 0
    const end = element.selectionEnd ?? 0
    if (end <= start) return null
    const full = element.value
    const raw = full.slice(start, end)
    const trimmed = raw.trim()
    if (!trimmed) return null
    const leadingTrim = raw.length - raw.trimStart().length
    const trailingTrim = raw.length - raw.trimEnd().length
    const effectiveStart = start + leadingTrim
    const effectiveEnd = Math.max(effectiveStart, end - trailingTrim)
    const lineStart = full.slice(0, effectiveStart).split('\n').length
    const lineEnd = full.slice(0, effectiveEnd).split('\n').length
    return {
      part: getPart(),
      text: trimmed.slice(0, 600),
      lineStart,
      lineEnd,
      paragraphLabel: detectParagraphLabel(lineStart),
      questionNo: detectQuestionNo(trimmed, lineStart),
    }
  }

  watch(getText, () => void measure())
  watch(getPart, async () => {
    await nextTick()
    if (input.value) input.value.scrollTop = 0
    syncScroll()
  })
  onMounted(() => {
    observer = new ResizeObserver(() => void measure())
    if (input.value) observer.observe(input.value)
    void measure()
  })
  onUnmounted(() => observer?.disconnect())

  return { input, gutter, mirror, widths, heights, lines, markers, syncScroll, focusField, getSelection }
}

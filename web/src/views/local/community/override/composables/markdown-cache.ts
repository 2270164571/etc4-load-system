import type { Part } from '../../../../../api/types'
import type { ExamDocument, JsonValue, OverrideIssue } from '../types'
import { getPart, partNames, partPaths, fieldDiff } from './editor-data'
import { object, string, array } from './markdown-model'
import type { MarkdownProblem } from './markdown-model'
import { serializeMarkdown } from './markdown-serialize'
import { parseMarkdown } from './markdown-parse'

export interface MarkdownCache {
  text: string
  source: string
  errors: MarkdownProblem[]
}

export function fingerprint(value: JsonValue | undefined): string {
  const ordered = (v: JsonValue | undefined): JsonValue =>
    Array.isArray(v)
      ? v.map(ordered)
      : v && typeof v === 'object'
        ? Object.fromEntries(Object.keys(v).sort().filter(key => v[key] !== undefined).map(key => [key, ordered(v[key])]))
        : v ?? null
  return JSON.stringify(ordered(value))
}

export function markdownCache(data: ExamDocument, part: Part): MarkdownCache | null {
  const entry = object(object(data.extraction?.override_markdown)[part])
  if (typeof entry.text !== 'string' || typeof entry.source !== 'string') return null
  return {
    text: entry.text,
    source: entry.source,
    errors: array(entry.errors).map(value => {
      const issue = object(value)
      return { line: Number(issue.line) || 1, path: string(issue.path), message: string(issue.message) }
    }),
  }
}

export function storeMarkdown(data: ExamDocument, part: Part, cache: MarkdownCache) {
  if (!data.extraction) data.extraction = {}
  const entries = object(data.extraction.override_markdown)
  data.extraction.override_markdown = {
    ...entries,
    [part]: { text: cache.text, source: cache.source, errors: cache.errors.map(issue => ({ ...issue })) },
  }
}

export function markdownIssues(data: ExamDocument): OverrideIssue[] {
  return (Object.keys(partNames) as Part[]).flatMap(part => {
    const cache = markdownCache(data, part)
    if (!cache || cache.source !== fingerprint(getPart(data, part))) return []
    return cache.errors.map((error, index) => ({
      id: `markdown-${part}-${index}`,
      part,
      path: error.path || partPaths[part],
      message: `第 ${error.line} 行：${error.message}`,
      severity: 'error' as const,
      line: error.line,
      markdown: true,
    }))
  })
}

export function reconcileMarkdown(part: Part, cache: MarkdownCache, value: JsonValue | null, level: string): MarkdownCache {
  let text = serializeMarkdown(part, value)
  try {
    const old = JSON.parse(cache.source) as JsonValue | null
    const parsed = parseMarkdown(part, cache.text, old, level)
    const changes = fieldDiff(old, value, partPaths[part])
    const replacements = changes.map(change => ({ change, span: parsed.spans.find(span => span.path === change.path) }))
    if (
      !parsed.errors.length &&
      replacements.every(
        ({ change, span }) =>
          span &&
          typeof change.before === 'string' &&
          typeof change.after === 'string' &&
          cache.text.slice(span.start, span.end) === change.before,
      )
    ) {
      let patched = cache.text
      replacements
        .sort((a, b) => b.span!.start - a.span!.start)
        .forEach(({ change, span }) => {
          patched = patched.slice(0, span!.start) + change.after + patched.slice(span!.end)
        })
      const checked = parseMarkdown(part, patched, value, level)
      if (!checked.errors.length && fingerprint(checked.value) === fingerprint(value)) text = patched
    }
  } catch {
    /* Regenerate markdown from the current structured module. */
  }
  const parsed = parseMarkdown(part, text, value, level)
  return { text, source: fingerprint(value), errors: parsed.errors }
}

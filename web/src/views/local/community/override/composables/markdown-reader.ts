import type { JsonObject, JsonValue } from '../types'
import type { MarkdownParagraph, MarkdownProblem, MarkdownSection, MarkdownSpan } from './markdown-model'
import { array, object, copy, string, setText, setArray } from './markdown-model'

export class MarkdownReader {
  readonly lines: string[]
  readonly offsets: number[] = []
  readonly spans: MarkdownSpan[] = []
  readonly paragraphs: MarkdownParagraph[] = []
  readonly errors: MarkdownProblem[] = []

  constructor(readonly source: string, readonly root: string) {
    this.lines = source.split('\n')
    let offset = 0
    for (const line of this.lines) {
      this.offsets.push(offset)
      offset += line.length + 1
    }
  }

  problem(line: number, message: string, path = this.root) {
    this.errors.push({ line: line + 1, path, message })
  }

  sections(start: number, end: number, level: number): MarkdownSection[] {
    const result: MarkdownSection[] = []
    for (let line = start; line < end; line++) {
      const match = /^(#{1,3})[ \t]+(.+?)\s*$/.exec(this.lines[line])
      if (!match || match[1].length !== level) continue
      if (result.length) result[result.length - 1].end = line
      result.push({ title: match[2], line, start: line + 1, end })
    }
    return result
  }

  range(start: number, end: number) {
    let first = start
    let last = end
    while (first < last && !this.lines[first].trim()) first++
    while (last > first && !this.lines[last - 1].trim()) last--
    return {
      start: this.offsets[first] ?? this.source.length,
      end: last > first ? (this.offsets[last - 1] + this.lines[last - 1].length) : (this.offsets[first] ?? this.source.length),
      line: first + 1,
    }
  }

  bind(path: string, value: string, start: number, end: number) {
    const raw = this.source.slice(start, end)
    const found = raw.indexOf(value)
    const trimmed = raw.indexOf(value.trim())
    const position = found >= 0 ? start + found : trimmed >= 0 ? start + trimmed - (value.length - value.trimStart().length) : start
    this.spans.push({
      path,
      value,
      start: position,
      end: Math.min(this.source.length, position + value.length),
      line: this.source.slice(0, position).split('\n').length,
    })
  }

  text(start: number, end: number, path: string, baseline: JsonValue | undefined, firstPrefix = 0): string {
    const range = this.range(start, end)
    const position = range.start + firstPrefix
    const raw = this.source.slice(position, range.end)
    const old = string(baseline)
    const value = raw.trim() === old.trim() ? old : raw.trim()
    this.bind(path, value, position, range.end)
    return value
  }

  body(section: MarkdownSection | undefined, path: string, baseline: JsonValue | undefined, required = true): string {
    if (!section) {
      if (required) this.problem(0, `缺少“${path.endsWith('directions') ? '作答要求' : '正文'}”标题`, path)
      return required ? string(baseline) : ''
    }
    return this.text(section.start, section.end, path, baseline)
  }

  paragraphList(section: MarkdownSection | undefined, path: string, baseline: JsonValue | undefined, sectionName: string): JsonValue[] {
    if (!section) {
      this.problem(0, '缺少正文标题', path)
      return array(baseline)
    }
    const range = this.range(section.start, section.end)
    const raw = this.source.slice(range.start, range.end)
    const old = array(baseline).map(string)
    const values = raw.trim() === old.join('\n\n').trim() ? old : raw.split(/\n[ \t]*\n+/).map(value => value.trim()).filter(Boolean)
    let cursor = range.start
    values.forEach((value, index) => {
      const found = this.source.indexOf(value, cursor)
      const start = found >= cursor && found <= range.end ? found : cursor
      this.bind(`${path}.${index}`, value, start, Math.min(start + value.length, range.end))
      this.paragraphs.push({ line: this.spans[this.spans.length - 1].line, label: `段 ${index + 1}`, section: sectionName })
      cursor = start + value.length
    })
    return values
  }

  labelled(start: number, end: number, path: string, baseline: JsonValue | undefined, kind: 'option' | 'paragraph' | 'statement'): JsonValue[] {
    const regex = kind === 'option' ? /^\s*(?:[-*]\s+)?([^\s)]*)[).]\s*/ : kind === 'paragraph' ? /^\[([^\]]*)\]\s*/ : /^(\d+)[.)]\s*/
    const entries: { line: number; label: string; prefix: number }[] = []
    for (let line = start; line < end; line++) {
      const match = regex.exec(this.lines[line])
      if (match) entries.push({ line, label: match[1], prefix: match[0].length })
      else if (this.lines[line].trim() && !entries.length) {
        this.problem(line, kind === 'paragraph' ? '段落应以 [A] 等原卷标签开头' : kind === 'statement' ? '题目应以“36.”等题号开头' : '选项应使用“- A) 内容”的格式', path)
      }
    }
    const old = array(baseline)
    return entries.map((entry, index) => {
      const key = kind === 'statement' ? 'number' : 'label'
      const match = old.find(item => string(object(item)[key]) === entry.label)
      const original = match ?? old[index]
      const row: JsonObject = original ? copy(original) : { [key]: '', content: '' }
      row[key] = string(row[key]) === entry.label ? row[key]! : entry.label
      const value = this.text(entry.line, entries[index + 1]?.line ?? end, `${path}.${index}.content`, row.content, entry.prefix)
      setText(row, 'content', value)
      if (kind === 'paragraph') this.paragraphs.push({ line: entry.line + 1, label: `[${entry.label}]`, section: '段落匹配' })
      return row
    })
  }

  questions(start: number, end: number, path: string, baseline: JsonValue | undefined): JsonValue[] {
    const entries: { line: number; number: string; prefix: number }[] = []
    for (let line = start; line < end; line++) {
      const match = /^(\d+)[.)]\s*/.exec(this.lines[line])
      if (match) entries.push({ line, number: match[1], prefix: match[0].length })
    }
    const old = array(baseline)
    if (!entries.length && this.lines.slice(start, end).some(line => line.trim())) {
      this.problem(start, '题目应以“46.”等题号开头', path)
    }
    return entries.map((entry, index) => {
      const last = entries[index + 1]?.line ?? end
      const matched = old.find(item => string(object(item).number) === entry.number)
      const original = matched ?? old[index]
      const row: JsonObject = original ? copy(original) : { number: '', text: '', options: [] }
      row.number = string(row.number) === entry.number ? row.number! : entry.number
      let optionsStart = last
      for (let line = entry.line + 1; line < last; line++) {
        if (/^\s*(?:[-*]\s+)?[A-Z][).]\s*/.test(this.lines[line])) {
          optionsStart = line
          break
        }
      }
      const content = this.text(entry.line, optionsStart, `${path}.${index}.text`, row.text, entry.prefix)
      setText(row, 'text', content)
      setArray(row, 'options', this.labelled(optionsStart, last, `${path}.${index}.options`, row.options, 'option'))
      return row
    })
  }

  introEnd(section: MarkdownSection): number {
    for (let line = section.start; line < section.end; line++) {
      if (/^###\s|^\d+[.)]\s*/.test(this.lines[line])) return line
    }
    return section.end
  }

  assertTitles(sections: MarkdownSection[], allowed: (title: string) => boolean) {
    const seen = new Set<string>()
    for (const section of sections) {
      if (!allowed(section.title)) this.problem(section.line, `无法识别标题“${section.title}”，请使用本模块的文档格式`)
      if (seen.has(section.title)) this.problem(section.line, `标题“${section.title}”重复`)
      seen.add(section.title)
    }
  }
}

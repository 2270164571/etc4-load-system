import type { Part } from '../../../../../api/types'
import type { JsonValue, JsonObject } from '../types'
import type { MarkdownResult } from './markdown-model'
import { partNames, partPaths, emptyPart } from './editor-data'
import { array, copy, object, string, setText, setArray } from './markdown-model'
import { MarkdownReader } from './markdown-reader'
import { serializeMarkdown } from './markdown-serialize'

export function parseMarkdown(part: Part, source: string, baseline: JsonValue | null, level = 'cet4'): MarkdownResult {
  const reader = new MarkdownReader(source, partPaths[part])
  const data = baseline === null ? emptyPart(part, level) : copy(baseline)
  const root = partPaths[part]
  const first = reader.lines.findIndex(line => line.trim())
  if (first < 0 || reader.lines[first].trim() !== `# ${partNames[part]}`) {
    reader.problem(Math.max(first, 0), `文档应以“# ${partNames[part]}”开头`)
  }
  const sections = reader.sections(Math.max(first + 1, 0), reader.lines.length, 2)
  const section = (title: string) => sections.find(item => item.title === title)
  const directions = section('作答要求')
  setText(data, 'directions', reader.body(directions, `${root}.directions`, data.directions))
  const allowed = new Set(['作答要求'])

  if (part === 'writing') {
    allowed.add('作文图像')
    const images = section('作文图像')
    const figures: JsonValue[] = []
    if (images) {
      for (let line = images.start; line < images.end; line++) {
        if (!reader.lines[line].trim()) continue
        const match = /^!\[(.*)\]\(<(.*)>\)\s*$/.exec(reader.lines[line])
        if (!match) {
          reader.problem(line, '图像应使用“![说明](<原图引用>)”格式', `${root}.figures`)
          continue
        }
        const original = array(data.figures).find(item => string(object(item).image_path) === match[2])
        if (!original) {
          reader.problem(line, '图像引用未关联来源，请保留原卷图像引用', `${root}.figures`)
          continue
        }
        const row = copy(original)
        row.description = match[1].replace(/\\]/g, ']')
        figures.push(row)
        reader.bind(`${root}.figures.${figures.length - 1}.description`, string(row.description), reader.offsets[line] + 2, reader.offsets[line] + reader.lines[line].length)
      }
    }
    setArray(data, 'figures', figures)
    if (directions) {
      const range = reader.range(directions.start, directions.end)
      const raw = reader.source.slice(range.start, range.end)
      let offset = range.start
      raw.split(/\n[ \t]*\n+/).filter(Boolean).forEach((text, index) => {
        const start = reader.source.indexOf(text, offset)
        reader.paragraphs.push({ line: reader.source.slice(0, start).split('\n').length, label: `段 ${index + 1}`, section: '作文' })
        offset = start + text.length
      })
    }
  } else if (part === 'translation') {
    allowed.add('翻译正文')
    setArray(data, 'content', reader.paragraphList(section('翻译正文'), `${root}.content`, data.content, '翻译'))
  } else if (part === 'reading_a') {
    allowed.add('阅读正文')
    allowed.add('词库')
    const old = JSON.stringify(data.paragraphs)
    setArray(data, 'paragraphs', reader.paragraphList(section('阅读正文'), `${root}.paragraphs`, data.paragraphs, '选词填空'))
    if (JSON.stringify(data.paragraphs) !== old) {
      data.blanks = array(data.paragraphs).flatMap(value => [...string(value).matchAll(/__(\d+)__/g)].map(match => Number(match[1])))
    }
    const bank = section('词库')
    if (bank) setArray(data, 'word_bank', reader.labelled(bank.start, bank.end, `${root}.word_bank`, data.word_bank, 'option'))
    else reader.problem(0, '缺少“词库”标题', `${root}.word_bank`)
  } else if (part === 'reading_b') {
    ;['文章标题', '阅读正文', '匹配题目'].forEach(title => allowed.add(title))
    setText(data, 'passage_title', reader.body(section('文章标题'), `${root}.passage_title`, data.passage_title, false))
    const body = section('阅读正文')
    const questions = section('匹配题目')
    if (body) setArray(data, 'paragraphs', reader.labelled(body.start, body.end, `${root}.paragraphs`, data.paragraphs, 'paragraph'))
    else reader.problem(0, '缺少“阅读正文”标题', `${root}.paragraphs`)
    if (questions) setArray(data, 'statements', reader.labelled(questions.start, questions.end, `${root}.statements`, data.statements, 'statement'))
    else reader.problem(0, '缺少“匹配题目”标题', `${root}.statements`)
  } else if (part === 'reading_c') {
    const passages: JsonValue[] = []
    const old = array(data.passages)
    for (const item of sections.filter(s => s.title !== '作答要求')) {
      const index = passages.length
      const row: JsonObject = old[index] ? copy(old[index]) : { label: '', intro: '', title: '', paragraphs: [], questions: [] }
      const path = `${root}.passages.${index}`
      const children = reader.sections(item.start, item.end, 3)
      const child = (title: string) => children.find(c => c.title === title)
      allowed.add(item.title)
      if (!/^Passage\s+/.test(item.title) && !old.some(value => string(object(value).label) === item.title)) {
        reader.problem(item.line, '文章标题应使用“## Passage One”或“## Passage Two”', path)
      }
      if (string(row.label) !== item.title && !(string(row.label) === '' && item.title === `Passage ${index === 0 ? 'One' : 'Two'}`)) {
        row.label = item.title
      }
      setText(row, 'intro', reader.text(item.start, children[0]?.line ?? item.end, `${path}.intro`, row.intro))
      setText(row, 'title', reader.body(child('文章标题'), `${path}.title`, row.title, false))
      setArray(row, 'paragraphs', reader.paragraphList(child('阅读正文'), `${path}.paragraphs`, row.paragraphs, item.title))
      const questions = child('题目')
      if (questions) setArray(row, 'questions', reader.questions(questions.start, questions.end, `${path}.questions`, row.questions))
      else reader.problem(item.line, '文章缺少“### 题目”标题', `${path}.questions`)
      reader.assertTitles(children, title => ['文章标题', '阅读正文', '题目'].includes(title))
      passages.push(row)
    }
    setArray(data, 'passages', passages)
  } else {
    allowed.add('原卷说明')
    setText(data, 'omitted_note', reader.body(section('原卷说明'), `${root}.omitted_note`, data.omitted_note, false))
    for (const suffix of ['a', 'b', 'c']) {
      const title = `Section ${suffix.toUpperCase()}`
      allowed.add(title)
      const item = section(title)
      const key = `section_${suffix}`
      if (!item) {
        if (data[key]) delete data[key]
        continue
      }
      const row: JsonObject = data[key] ? copy(data[key]) : { title, directions: '', questions: [] }
      const path = `${root}.${key}`
      const groups: JsonValue[] = []
      const old = array(row.questions)
      const children = reader.sections(item.start, item.end, 3)
      setText(row, 'directions', reader.text(item.start, children[0]?.line ?? item.end, `${path}.directions`, row.directions))
      for (const group of children) {
        const index = groups.length
        const value: JsonObject = old[index] ? copy(old[index]) : { intro: '', items: [] }
        const groupPath = `${path}.questions.${index}`
        const end = reader.introEnd(group)
        setText(value, 'intro', reader.text(group.start, end, `${groupPath}.intro`, value.intro))
        setArray(value, 'items', reader.questions(end, group.end, `${groupPath}.items`, value.items))
        groups.push(value)
      }
      reader.assertTitles(children, t => /^题组\s+\d+$/.test(t))
      setArray(row, 'questions', groups)
      if (!('title' in row)) row.title = title
      data[key] = row
    }
  }

  reader.assertTitles(sections, title => allowed.has(title))
  const prefixEnd = sections[0]?.line ?? reader.lines.length
  for (let line = Math.max(first + 1, 0); line < prefixEnd; line++) {
    if (reader.lines[line].trim()) reader.problem(line, '正文应放在对应的模块标题下方')
  }
  const value = baseline === null && source === serializeMarkdown(part, null) ? null : data
  return { value, spans: reader.spans, paragraphs: reader.paragraphs, errors: reader.errors }
}

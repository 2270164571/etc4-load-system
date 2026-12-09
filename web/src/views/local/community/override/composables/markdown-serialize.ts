import type { Part } from '../../../../../api/types'
import type { JsonValue } from '../types'
import { partNames } from './editor-data'
import { object, array, string } from './markdown-model'

export function serializeMarkdown(part: Part, value: JsonValue | null): string {
  const data = object(value)
  const blocks: string[] = [`# ${partNames[part]}`]
  const heading = (level: number, title: string) => blocks.push(`${'#'.repeat(level)} ${title}`)
  const text = (v: JsonValue | undefined) => {
    const content = string(v)
    if (content) blocks.push(content)
  }
  const field = (level: number, title: string, v: JsonValue | undefined) => {
    heading(level, title)
    text(v)
  }
  const paragraphs = (v: JsonValue | undefined) => array(v).forEach(text)
  const options = (v: JsonValue | undefined) => {
    const lines = array(v).map(item => {
      const row = object(item)
      return `- ${string(row.label)}) ${string(row.content)}`
    })
    if (lines.length) blocks.push(lines.join('\n'))
  }
  const questions = (v: JsonValue | undefined) =>
    array(v).forEach(item => {
      const row = object(item)
      blocks.push(`${string(row.number)}. ${string(row.text)}`)
      options(row.options)
    })

  field(2, '作答要求', data.directions)
  if (part === 'writing') {
    if (array(data.figures).length) {
      heading(2, '作文图像')
      array(data.figures).forEach(item => {
        const row = object(item)
        blocks.push(`![${string(row.description).replace(/]/g, '\\]')}](<${string(row.image_path)}>)`)
      })
    }
  } else if (part === 'translation') {
    heading(2, '翻译正文')
    paragraphs(data.content)
  } else if (part === 'reading_a') {
    heading(2, '阅读正文')
    paragraphs(data.paragraphs)
    heading(2, '词库')
    options(data.word_bank)
  } else if (part === 'reading_b') {
    if (string(data.passage_title)) field(2, '文章标题', data.passage_title)
    heading(2, '阅读正文')
    array(data.paragraphs).forEach(item => {
      const row = object(item)
      blocks.push(`[${string(row.label)}] ${string(row.content)}`)
    })
    heading(2, '匹配题目')
    array(data.statements).forEach(item => {
      const row = object(item)
      blocks.push(`${string(row.number)}. ${string(row.content)}`)
    })
  } else if (part === 'reading_c') {
    array(data.passages).forEach((item, index) => {
      const row = object(item)
      heading(2, string(row.label) || `Passage ${index === 0 ? 'One' : 'Two'}`)
      text(row.intro)
      if (string(row.title)) field(3, '文章标题', row.title)
      heading(3, '阅读正文')
      paragraphs(row.paragraphs)
      heading(3, '题目')
      questions(row.questions)
    })
  } else {
    if (string(data.omitted_note)) field(2, '原卷说明', data.omitted_note)
    for (const suffix of ['a', 'b', 'c']) {
      if (!data[`section_${suffix}`]) continue
      const section = object(data[`section_${suffix}`])
      heading(2, `Section ${suffix.toUpperCase()}`)
      text(section.directions)
      array(section.questions).forEach((item, index) => {
        const row = object(item)
        heading(3, `题组 ${index + 1}`)
        text(row.intro)
        questions(row.items)
      })
    }
  }
  return blocks.join('\n\n') + '\n'
}

<script setup lang="ts">
import type { Part } from '../../../../../api/types'
import type { MarkdownResult } from '../composables/markdown-model'
import { partNames } from '../composables/editor-data'
import { useMarkdownEditor, type EditorTextSelection } from './MarkdownEditor'

const props = defineProps<{ text: string; analysis: MarkdownResult; part: Part; readonly: boolean; selectHint?: boolean }>()
const emit = defineEmits<{ 'update:text': [value: string]; 'select-text': [selection: EditorTextSelection] }>()
const { input, gutter, mirror, widths, heights, lines, markers, syncScroll, focusField, getSelection } = useMarkdownEditor(
  () => props.text,
  () => props.analysis,
  () => props.part,
)

function notifySelection() {
  const sel = getSelection()
  if (sel) emit('select-text', sel)
}

defineExpose({ focusField, getSelection })
</script>
<template>
  <section class="markdown-editor" :class="{ 'markdown-editor--selecting': selectHint }" aria-label="Markdown 修订编辑器">
    <div class="markdown-editor-heading">
      <div class="markdown-editor-heading-left">
        <span>Markdown · {{ analysis.paragraphs.length }} 个自然段</span>
        <span v-if="selectHint" class="markdown-select-badge" role="status">划词定位中：拖选正文即可填入右侧报错位置</span>
      </div>
      <details class="markdown-format-help">
        <summary>格式说明</summary>
        <p>保留模块标题和正文标题；空一行表示自然段。题目用“46.”，选项用“- A)”。段落匹配保留 [A] 等原卷标签。侧边段号仅用于校对。</p>
      </details>
    </div>
    <div class="markdown-editor-body">
      <div ref="gutter" class="markdown-gutter" aria-label="行号与段号">
        <div v-for="(_, index) in lines" :key="index" class="markdown-gutter-line" :style="{ height: `${heights[index] || 22}px` }">
          <span>{{ index + 1 }}</span>
          <strong v-if="markers.get(index + 1)" :title="`${markers.get(index + 1)!.section} · ${markers.get(index + 1)!.label}`">{{ markers.get(index + 1)!.label }}</strong>
        </div>
      </div>
      <textarea
        ref="input"
        class="markdown-input"
        :aria-label="`${partNames[part]} Markdown 正文`"
        :value="text"
        :readonly="readonly"
        spellcheck="false"
        wrap="soft"
        @input="emit('update:text', ($event.target as HTMLTextAreaElement).value)"
        @scroll="syncScroll"
        @mouseup="notifySelection"
        @keyup="notifySelection"
      ></textarea>
      <div ref="mirror" class="markdown-measure" :style="{ width: `${widths}px` }" aria-hidden="true">
        <div v-for="(line, index) in lines" :key="index">{{ line || '\u200b' }}</div>
      </div>
    </div>
    <div v-if="analysis.errors.length" class="markdown-editor-problem" role="status">
      <span>第 {{ analysis.errors[0].line }} 行：{{ analysis.errors[0].message }}</span>
      <small>共 {{ analysis.errors.length }} 项格式提示 · 请修正后再保存</small>
    </div>
  </section>
</template>

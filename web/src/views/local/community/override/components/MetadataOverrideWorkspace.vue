<script setup lang="ts">
import { ref } from 'vue'
import type { LocalOverrideWorkspace } from '../../../../../api/community-types'
import type { AnswerDocument, AnswerMaterial } from '../../../../../api/answer-types'
import Icon from '../../../../../components/Icon.vue'

const props = defineProps<{
  workspace: LocalOverrideWorkspace
  answerUnits: AnswerMaterial[]
  answerDocs: Record<string, AnswerDocument | null>
  mediaBusy: boolean
  feedbackActive: boolean
}>()

const emit = defineEmits<{
  toggleFeedback: []
  uploadMedia: [mediaType: 'exam_pdf' | 'answer_pdf' | 'audio', file: File]
  revertMedia: [mediaType: 'exam_pdf' | 'answer_pdf' | 'audio']
  openExamPdf: []
  openAnswerPdf: []
  openAudio: []
  openAnswerUnit: [unitId: string]
}>()

const examPdfInput = ref<HTMLInputElement | null>(null)
const answerPdfInput = ref<HTMLInputElement | null>(null)
const audioInput = ref<HTMLInputElement | null>(null)

function fmtBytes(n?: number): string {
  if (!n) return '—'
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

function layerLabel(layer?: 'local' | 'official' | null): { text: string; tone: string } {
  if (layer === 'local') return { text: '本地覆盖', tone: 'status-blue' }
  if (layer === 'official') return { text: '官方资源', tone: 'status-green' }
  return { text: '未挂载', tone: 'status-muted' }
}

function onPick(mediaType: 'exam_pdf' | 'answer_pdf' | 'audio', event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) emit('uploadMedia', mediaType, file)
}
</script>

<template>
  <div class="override-module-wrap mod-panel-card">
    <div class="override-content-toolbar override-part-toolbar">
      <div class="override-part-title">
        <h2>试卷元信息与资源</h2>
        <span class="override-status part-title-status status-green">
          官方 {{ workspace.official_version || `v${workspace.official_revision}` }}
        </span>
      </div>
      <div class="override-part-actions">
        <button
          type="button"
          class="secondary-button"
          :class="{ 'override-tool-active': feedbackActive }"
          :aria-pressed="feedbackActive"
          title="上报级别、年份、月份、套号错误或重复收录"
          @click="emit('toggleFeedback')"
        >
          <Icon name="flag" />元信息报错
        </button>
      </div>
    </div>

    <input ref="examPdfInput" type="file" accept=".pdf,application/pdf" class="sr-only" @change="onPick('exam_pdf', $event)" />
    <input ref="answerPdfInput" type="file" accept=".pdf,application/pdf" class="sr-only" @change="onPick('answer_pdf', $event)" />
    <input ref="audioInput" type="file" accept=".mp3,.m4a,.aac,.wav,.ogg,.flac,audio/*" class="sr-only" @change="onPick('audio', $event)" />

    <div class="override-editor-scroll mod-meta-body">
      <div class="mod-card">
        <h3>基础身份信息</h3>
        <dl class="mod-meta-grid">
          <div><dt>试卷编号</dt><dd><code>{{ workspace.exam_id }}</code></dd></div>
          <div><dt>试卷标题</dt><dd>{{ workspace.title }}</dd></div>
          <div><dt>考试级别</dt><dd>{{ workspace.metadata?.level === 'cet6' ? '大学英语六级 (CET-6)' : '大学英语四级 (CET-4)' }}</dd></div>
          <div><dt>考试时间</dt><dd>{{ workspace.metadata?.year || '—' }} 年 {{ workspace.metadata?.month || '—' }} 月</dd></div>
          <div><dt>套卷序号</dt><dd>第 {{ workspace.metadata?.set_number || '—' }} 套</dd></div>
          <div><dt>同步与覆盖状态</dt><dd>{{ workspace.local_modified ? `本地已修订 ${workspace.modified_parts.length} 个板块` : '与官方基线一致' }}</dd></div>
        </dl>
      </div>

      <div class="mod-card">
        <h3>配套媒体资源（支持本机快捷替换与还原）</h3>
        <div class="mod-resource-list">
          <div class="mod-resource-row">
            <div class="mod-resource-main">
              <div class="mod-resource-head">
                <strong>原卷 PDF</strong>
                <span class="override-status" :class="layerLabel(workspace.media_layers?.exam_pdf).tone">
                  {{ layerLabel(workspace.media_layers?.exam_pdf).text }}
                </span>
              </div>
              <p>
                {{ workspace.media_files?.exam_pdf ? `${workspace.media_files.exam_pdf.filename} · ${fmtBytes(workspace.media_files.exam_pdf.size)}` : '尚未挂载原卷 PDF 文件' }}
              </p>
            </div>
            <div class="mod-resource-actions">
              <button v-if="workspace.has_exam_pdf" type="button" class="text-button" @click="emit('openExamPdf')">查看</button>
              <button type="button" class="secondary-button" :disabled="mediaBusy" @click="examPdfInput?.click()">
                {{ workspace.has_exam_pdf ? '替换' : '导入' }}
              </button>
              <button
                v-if="workspace.media_layers?.exam_pdf === 'local'"
                type="button"
                class="text-button"
                :disabled="mediaBusy"
                @click="emit('revertMedia', 'exam_pdf')"
              >
                还原官方
              </button>
            </div>
          </div>

          <div class="mod-resource-row">
            <div class="mod-resource-main">
              <div class="mod-resource-head">
                <strong>答案解析 PDF</strong>
                <span class="override-status" :class="layerLabel(workspace.media_layers?.answer_pdf).tone">
                  {{ layerLabel(workspace.media_layers?.answer_pdf).text }}
                </span>
              </div>
              <p>
                {{ workspace.media_files?.answer_pdf ? `${workspace.media_files.answer_pdf.filename} · ${fmtBytes(workspace.media_files.answer_pdf.size)}` : '尚未挂载答案 PDF 文件' }}
              </p>
            </div>
            <div class="mod-resource-actions">
              <button v-if="workspace.has_answer_pdf" type="button" class="text-button" @click="emit('openAnswerPdf')">查看</button>
              <button type="button" class="secondary-button" :disabled="mediaBusy" @click="answerPdfInput?.click()">
                {{ workspace.has_answer_pdf ? '替换' : '导入' }}
              </button>
              <button
                v-if="workspace.media_layers?.answer_pdf === 'local'"
                type="button"
                class="text-button"
                :disabled="mediaBusy"
                @click="emit('revertMedia', 'answer_pdf')"
              >
                还原官方
              </button>
            </div>
          </div>

          <div class="mod-resource-row">
            <div class="mod-resource-main">
              <div class="mod-resource-head">
                <strong>听力音频</strong>
                <span class="override-status" :class="layerLabel(workspace.media_layers?.audio).tone">
                  {{ layerLabel(workspace.media_layers?.audio).text }}
                </span>
              </div>
              <p>
                {{ workspace.media_files?.audio ? `${workspace.media_files.audio.filename} · ${fmtBytes(workspace.media_files.audio.size)}` : '尚未挂载听力音频文件' }}
              </p>
            </div>
            <div class="mod-resource-actions">
              <button type="button" class="text-button" @click="emit('openAudio')">试听</button>
              <button type="button" class="secondary-button" :disabled="mediaBusy" @click="audioInput?.click()">
                {{ workspace.has_audio ? '替换' : '导入' }}
              </button>
              <button
                v-if="workspace.media_layers?.audio === 'local'"
                type="button"
                class="text-button"
                :disabled="mediaBusy"
                @click="emit('revertMedia', 'audio')"
              >
                还原官方
              </button>
            </div>
          </div>
        </div>
      </div>

      <div v-if="answerUnits.length" class="mod-card">
        <h3>结构化答案覆盖状态</h3>
        <div class="mod-unit-chips">
          <button
            v-for="u in answerUnits"
            :key="u.id"
            type="button"
            class="mod-unit-chip"
            @click="emit('openAnswerUnit', u.id)"
          >
            <span>{{ u.title }}</span>
            <span
              class="override-status"
              :class="answerDocs[u.id]?.answer_layer === 'local' ? 'status-blue' : answerDocs[u.id] ? 'status-green' : 'status-muted'"
            >
              {{ answerDocs[u.id]?.answer_layer === 'local' ? '本地修订' : answerDocs[u.id] ? '官方答案' : '暂无' }}
            </span>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

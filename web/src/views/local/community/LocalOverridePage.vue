<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import Icon from '../../../components/Icon.vue'
import PdfViewer from '../workbench/components/PdfViewer.vue'
import PreviewPaper from '../workbench/components/PreviewPaper.vue'
import { communityApi } from '../../../api/modules/community'
import MarkdownEditor from './override/components/MarkdownEditor.vue'
import StructureCheckPanel from './override/components/StructureCheckPanel.vue'
import ContentFeedbackPanel from './override/components/ContentFeedbackPanel.vue'
import PartPatchesPanel from './override/components/PartPatchesPanel.vue'
import PdfFeedbackPanel from './override/components/PdfFeedbackPanel.vue'
import AnswerOverrideWorkspace from './override/components/AnswerOverrideWorkspace.vue'
import AudioOverrideWorkspace from './override/components/AudioOverrideWorkspace.vue'
import MetadataOverrideWorkspace from './override/components/MetadataOverrideWorkspace.vue'
import OverrideReferencePane from './override/components/OverrideReferencePane.vue'
import AnswerFeedbackPanel from './override/components/AnswerFeedbackPanel.vue'
import AudioFeedbackPanel from './override/components/AudioFeedbackPanel.vue'
import MetadataFeedbackPanel from './override/components/MetadataFeedbackPanel.vue'
import { useLocalOverridePage } from './override/composables/useLocalOverridePage'
import './override/styles/override-editor.css'
import './override/styles/markdown-editor.css'
import './override/styles/review-carousel.css'
import './override/styles/source-preview.css'
import './override/styles/override-modules.css'

const {
  workspace,
  note,
  activePart,
  tab,
  switchTab,
  isPartView,
  reviewSlide,
  reviewSlides,
  loading,
  saving,
  busy,
  mediaBusy,
  error,
  notice,
  showSource,
  sourceUrl,
  answerPdfUrl,
  audioUrl,
  listeningEffectiveData,
  sourceView,
  preview,
  previewLoading,
  previewError,
  markdownEditor,
  markdownText,
  markdownAnalysis,
  updateMarkdown,
  dirty,
  dirtyParts,
  formatIssues,
  structureIssues,
  partIssues,
  partStatuses,
  livePartDiffs,
  activePartDiff,
  partNames,
  partOrder,
  displayValue,
  selectReviewSlide,
  navigateReviewSlides,
  focusIssue,
  checkStructure,
  save,
  discardUnsaved,
  revert,
  reload,
  goBack,
  goSubmitPatch,
  publishModalOpen,
  publishLoading,
  publishSubmitting,
  publishPreview,
  selectedExamPatchParts,
  selectedAnswerPatchParts,
  publishNote,
  alsoSubmitToReview,
  publishError,
  closePublishPatchModal,
  toggleExamPatchPart,
  toggleAnswerPatchPart,
  submitPublishPatches,
  jumpToEditPart,
  regionExtract,
  toggleRegionExtract,
  applyRegionReplace,
  applyRegionAppend,
  contentFeedback,
  toggleContentFeedback,
  closeContentFeedback,
  cancelContentFeedback,
  showFeedback,
  partPatches,
  showPatches,
  closePatches,
  showAnswerPatches,
  closeAnswerPatches,
  handleEditorTextSelect,
  leftMode,
  pdfFeedback,
  togglePdfFeedback,
  closePdfFeedback,
  cancelPdfFeedback,
  pdfCaptureMode,
  pdfCaptureRegions,
  handlePdfAddRegion,
  handlePdfRemoveRegion,
  answerOverride,
  answerSelection,
  toggleAnswerFeedback,
  handleAnswerTextSelect,
  audioCurrentTime,
  toggleAudioFeedback,
  toggleMetadataFeedback,
  uploadLocalMedia,
  revertLocalMedia,
  showPdf,
  showDraft,
  refreshPreview,
  navigateSource,
} = useLocalOverridePage()

const quickExamPdfInput = ref<HTMLInputElement | null>(null)
const quickAnswerPdfInput = ref<HTMLInputElement | null>(null)

function onQuickPdfFile(mediaType: 'exam_pdf' | 'answer_pdf', event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) void uploadLocalMedia(mediaType, file)
}

function openAnswerUnitFromMeta(unitId: string) {
  answerOverride.activeUnitId = unitId
  switchTab('answers')
}
</script>
<template>
  <section class="override-page override-page--editing" :class="{ 'mobile-source': showSource }">
    <input ref="quickExamPdfInput" type="file" accept=".pdf,application/pdf" class="sr-only" @change="onQuickPdfFile('exam_pdf', $event)" />
    <input ref="quickAnswerPdfInput" type="file" accept=".pdf,application/pdf" class="sr-only" @change="onQuickPdfFile('answer_pdf', $event)" />

    <div class="override-main-column">
      <div class="override-heading">
        <div class="override-heading-title">
          <div class="override-heading-copy">
            <span class="override-eyebrow">卷册 · 本地修订</span>
            <div class="override-heading-row">
              <h1>{{ workspace ? workspace.title : loading ? '正在读取试卷…' : '本地修订' }}</h1>
              <button type="button" class="override-back-button" :disabled="busy || saving" @click="goBack">
                <Icon name="arrow" />
                <span>返回列表</span>
              </button>
            </div>
            <p v-if="workspace">
              官方基准 {{ workspace.official_version || `v${workspace.official_revision}` }} ·
              {{
                workspace.local_modified
                  ? `已修订 ${workspace.modified_parts.length} 个正文板块（仅写入本地覆盖层，不改动官方基线）`
                  : '当前正文与官方基线一致 · 支持一站式校对正文、答案解析、听力音频与配套资源'
              }}
            </p>
          </div>
        </div>
        <div v-if="workspace" class="override-heading-actions">
          <span class="override-save-status" role="status">
            {{
              saving
                ? '正在保存…'
                : dirty || answerOverride.dirty
                  ? `有未保存修改（正文 ${dirtyParts.length} · 答案 ${answerOverride.dirtyUnitIds.length}）`
                  : workspace.local_modified
                    ? `本地修订已保存 · ${workspace.official_version || `v${workspace.official_revision}`}`
                    : `与官方基线一致 · ${workspace.official_version || `v${workspace.official_revision}`}`
            }}
          </span>
          <div class="override-heading-checks">
            <button class="secondary-button" :disabled="busy || saving" @click="checkStructure">结构检查</button>
            <button v-if="workspace.local_modified || dirty || (workspace.answer_diffs?.length || 0) > 0" class="secondary-button" :disabled="busy || saving" @click="goSubmitPatch">发布社区补丁</button>
            <button v-if="workspace.local_modified" class="secondary-button" :disabled="busy || saving" @click="revert()">整卷还原官方</button>
          </div>
        </div>
      </div>

      <div v-if="loading && !workspace" class="override-empty">
        <span class="spinner"></span>
        <h2>正在读取试卷内容…</h2>
      </div>

      <template v-else-if="workspace">
        <template v-if="leftMode === 'pdf_feedback'">
          <button class="secondary-button override-mobile-source-toggle" @click="showSource = true">
            前往 {{ pdfFeedback.kindLabel }} 框选位置
          </button>
          <PdfFeedbackPanel
            :pdf-kind="pdfFeedback.pdfKind"
            :exam-title="workspace.title"
            :exam-version="workspace.official_version || `v${workspace.official_revision}`"
            :has-exam-pdf="pdfFeedback.pdfKind === 'answer_pdf' ? Boolean(workspace.has_answer_pdf) : Boolean(workspace.has_exam_pdf)"
            :subtype-code="pdfFeedback.subtypeCode"
            :subtypes="pdfFeedback.subtypes"
            :active-subtype="pdfFeedback.activeSubtype"
            :page-number="pdfFeedback.pageNumber"
            :description="pdfFeedback.description"
            :capture-regions="pdfFeedback.captureRegions"
            :screenshot-url="pdfFeedback.screenshotUrl"
            :capturing="pdfFeedback.capturing"
            :capture-pulse="pdfFeedback.capturePulse"
            :similar="pdfFeedback.similar"
            :requires-description="pdfFeedback.requiresDescription"
            :touched="pdfFeedback.touched"
            :validation-error="pdfFeedback.validationError"
            :can-submit="pdfFeedback.canSubmit"
            :busy="pdfFeedback.busy"
            :error="pdfFeedback.error"
            :notice="pdfFeedback.notice"
            :submitted-ticket="pdfFeedback.submittedTicket"
            @update:subtype-code="pdfFeedback.subtypeCode = $event"
            @update:page-number="pdfFeedback.pageNumber = $event"
            @update:description="pdfFeedback.description = $event"
            @blur="pdfFeedback.touched = true"
            @clear-capture="pdfFeedback.clearCapture"
            @open-pdf-pane="showSource = true"
            @upvote="pdfFeedback.upvote"
            @submit="pdfFeedback.submit"
            @reset="pdfFeedback.resetForm"
            @cancel="cancelPdfFeedback"
            @close="closePdfFeedback"
          />
        </template>

        <template v-else>
          <div class="override-editor-toolbar">
            <div class="override-tabs" role="tablist" aria-label="修订模块">
              <button role="tab" :aria-selected="tab === 'edit'" :class="{ active: tab === 'edit' }" @click="switchTab('edit')">
                试卷正文
              </button>
              <button role="tab" :aria-selected="tab === 'answers'" :class="{ active: tab === 'answers' }" @click="switchTab('answers')">
                答案解析<span v-if="answerOverride.dirtyUnitIds.length">{{ answerOverride.dirtyUnitIds.length }}</span>
              </button>
              <button role="tab" :aria-selected="tab === 'audio'" :class="{ active: tab === 'audio' }" @click="switchTab('audio')">
                听力音频
              </button>
              <button role="tab" :aria-selected="tab === 'metadata'" :class="{ active: tab === 'metadata' }" @click="switchTab('metadata')">
                元信息与资源
              </button>
              <button role="tab" :aria-selected="tab === 'diffs'" :class="{ active: tab === 'diffs' }" @click="switchTab('diffs')">
                官方差异<span v-if="livePartDiffs.length + (workspace.answer_diffs?.length || 0) + (workspace.media_diffs?.length || 0)">
                  {{ livePartDiffs.length + (workspace.answer_diffs?.length || 0) + (workspace.media_diffs?.length || 0) }}
                </span>
              </button>
            </div>
            <button class="text-button" :disabled="busy || saving" @click="reload">刷新内容</button>
          </div>

          <button class="secondary-button override-mobile-source-toggle" @click="showSource = true">
            查看右侧对照 / 报错
          </button>

          <!-- 1. 答案解析工作区 -->
          <AnswerOverrideWorkspace
            v-if="tab === 'answers'"
            :exam-id="workspace.exam_id"
            :workspace="answerOverride.workspace"
            :units="answerOverride.units"
            :active-unit-id="answerOverride.activeUnitId"
            :active-unit="answerOverride.activeUnit"
            :active-document="answerOverride.activeDocument"
            :markdown="answerOverride.activeMarkdown"
            :parsed-result="answerOverride.activeParse.value"
            :parse-errors="answerOverride.activeParse.errors"
            :unit-statuses="answerOverride.unitStatuses"
            :active-dirty="answerOverride.activeDirty"
            :loading="answerOverride.loading"
            :saving="answerOverride.saving"
            :generating="answerOverride.generating"
            :active-run="answerOverride.activeRun"
            :tracked-run="answerOverride.trackedRun"
            :last-failed-run="answerOverride.lastFailedRun"
            :progress-open="answerOverride.progressOpen"
            :can-generate-selection="answerOverride.canGenerateSelection"
            :error="answerOverride.error"
            :notice="answerOverride.notice"
            :feedback-active="sourceView === 'answer_feedback'"
            @update:active-unit-id="answerOverride.activeUnitId = $event"
            @update:markdown="answerOverride.updateMarkdown"
            @select-text="handleAnswerTextSelect"
            @toggle-feedback="toggleAnswerFeedback"
            @save="answerOverride.saveActive"
            @discard="answerOverride.discardActive"
            @revert="answerOverride.revertActive"
            @reload="answerOverride.load(true)"
            @generate-batch="answerOverride.generateBatch"
            @retry-run="answerOverride.retryRun"
            @open-progress="answerOverride.openProgress(answerOverride.activeRun?.id || answerOverride.lastFailedRun?.id)"
            @close-progress="answerOverride.closeProgress()"
            @cancel-run="answerOverride.cancelRun"
          />

          <!-- 2. 听力音频工作区 -->
          <AudioOverrideWorkspace
            v-else-if="tab === 'audio'"
            :exam-title="workspace.title"
            :exam-level="workspace.metadata?.level || 'cet4'"
            :exam-year="workspace.metadata?.year"
            :exam-month="workspace.metadata?.month"
            :set-number="workspace.metadata?.set_number"
            :has-audio="Boolean(workspace.has_audio)"
            :audio-url="audioUrl"
            :audio-meta="workspace.media_files?.audio ?? null"
            :media-busy="mediaBusy"
            :feedback-active="sourceView === 'audio_feedback'"
            @time-change="audioCurrentTime = $event"
            @toggle-feedback="toggleAudioFeedback"
            @upload-audio="uploadLocalMedia('audio', $event)"
            @revert-audio="revertLocalMedia('audio')"
          />

          <!-- 3. 试卷元信息与资源工作区 -->
          <MetadataOverrideWorkspace
            v-else-if="tab === 'metadata'"
            :workspace="workspace"
            :answer-units="answerOverride.units"
            :answer-docs="answerOverride.workspace?.documents || {}"
            :media-busy="mediaBusy"
            :feedback-active="sourceView === 'metadata_feedback'"
            @toggle-feedback="toggleMetadataFeedback"
            @upload-media="uploadLocalMedia"
            @revert-media="revertLocalMedia"
            @open-exam-pdf="showPdf(); showSource = true"
            @open-answer-pdf="switchTab('answers'); sourceView = 'answer_pdf'; showSource = true"
            @open-audio="switchTab('audio')"
            @open-answer-unit="openAnswerUnitFromMeta"
          />

          <!-- 4. 试卷正文校对 & 官方差异 -->
          <template v-else>
            <div class="override-editor-workspace" :class="{ 'override-editor-workspace--exam': !isPartView }">
              <aside v-if="isPartView" class="override-part-nav" aria-label="修订板块">
                <button
                  v-for="key in partOrder"
                  :key="key"
                  :class="{ active: activePart === key }"
                  :title="partStatuses[key].title"
                  @click="activePart = key"
                >
                  <span>{{ partNames[key] }}</span>
                  <span v-if="partStatuses[key].short" class="part-nav-pill" :class="partStatuses[key].tone">{{ partStatuses[key].short }}</span>
                  <span v-else class="part-review-dot reviewed">✓</span>
                </button>
                <div class="override-nav-foot">
                  <span>官方 {{ workspace.official_version || `v${workspace.official_revision}` }}</span>
                  <span>已修订 {{ livePartDiffs.length }} / 6</span>
                </div>
              </aside>

              <div class="override-edit-column">
                <div v-if="tab === 'edit'" class="override-content-toolbar override-part-toolbar">
                  <div class="override-part-title">
                    <h2>{{ partNames[activePart] }}</h2>
                    <button
                      v-if="partStatuses[activePart].issues"
                      type="button"
                      class="override-status part-title-status"
                      :class="partStatuses[activePart].tone"
                      :title="partStatuses[activePart].title"
                      @click="selectReviewSlide(1)"
                    >
                      {{ partStatuses[activePart].label }}
                    </button>
                    <span v-else class="override-status part-title-status" :class="partStatuses[activePart].tone" :title="partStatuses[activePart].title">
                      {{ partStatuses[activePart].label }}
                    </span>
                  </div>
                  <div class="override-part-actions">
                    <button
                      class="secondary-button"
                      :class="{ 'override-tool-active': regionExtract.active }"
                      type="button"
                      aria-label="截图提取"
                      :disabled="busy || saving || !workspace.has_exam_pdf"
                      :title="workspace.has_exam_pdf ? '在原卷 PDF 上拖拽框选区域提取正文' : '尚未挂载原卷 PDF，请先导入'"
                      @click="toggleRegionExtract"
                    >
                      截图提取<span v-if="regionExtract.regions.length" class="override-proof-count" aria-hidden="true">{{ regionExtract.regions.length }}</span>
                    </button>
                    <button
                      class="secondary-button"
                      :class="{ 'override-tool-active': sourceView === 'feedback' }"
                      type="button"
                      aria-label="内容报错"
                      :aria-pressed="sourceView === 'feedback'"
                      title="对当前文章正文内容报错，点击后可在左侧拖选文字定位"
                      @click="toggleContentFeedback"
                    >
                      <Icon name="flag" />报错
                    </button>
                    <button v-if="activePartDiff" class="secondary-button" type="button" @click="selectReviewSlide(2)">
                      本板块差异（{{ activePartDiff.changes.length }}）
                    </button>
                    <button
                      v-if="workspace.parts[activePart]?.modified"
                      class="secondary-button"
                      type="button"
                      :disabled="busy || saving"
                      @click="revert([activePart])"
                    >
                      还原此板块
                    </button>
                  </div>
                </div>

                <div v-else class="override-content-toolbar override-exam-toolbar">
                  <div class="override-exam-summary">
                    <span>相对官方基线差异</span>
                    <span>共 {{ livePartDiffs.length }} 个板块有变动</span>
                    <span>官方 {{ workspace.official_version || `v${workspace.official_revision}` }}</span>
                  </div>
                </div>

                <div v-if="tab === 'edit'" class="override-review-carousel" role="region" aria-roledescription="轮播" aria-label="模块修订内容">
                  <div class="override-carousel-viewport">
                    <div class="override-carousel-track" :style="{ transform: `translateX(-${reviewSlide * 100}%)` }">
                      <div
                        id="override-review-slide-0"
                        class="override-editor-scroll override-carousel-slide override-markdown-slide"
                        role="tabpanel"
                        aria-labelledby="override-review-dot-0"
                        :aria-hidden="reviewSlide !== 0"
                        :inert="reviewSlide !== 0"
                      >
                        <MarkdownEditor
                          ref="markdownEditor"
                          :part="activePart"
                          :text="markdownText"
                          :analysis="markdownAnalysis"
                          :readonly="saving || busy"
                          :select-hint="sourceView === 'feedback'"
                          @update:text="updateMarkdown"
                          @select-text="handleEditorTextSelect"
                        />
                      </div>
                      <div
                        id="override-review-slide-1"
                        class="override-editor-scroll override-carousel-slide override-results-slide"
                        role="tabpanel"
                        aria-labelledby="override-review-dot-1"
                        :aria-hidden="reviewSlide !== 1"
                        :inert="reviewSlide !== 1"
                      >
                        <StructureCheckPanel :issues="partIssues" :part-name="partNames[activePart]" :dirty="dirty" @locate="focusIssue" />
                      </div>
                      <div
                        id="override-review-slide-2"
                        class="override-editor-scroll override-carousel-slide override-results-slide"
                        role="tabpanel"
                        aria-labelledby="override-review-dot-2"
                        :aria-hidden="reviewSlide !== 2"
                        :inert="reviewSlide !== 2"
                      >
                        <div class="override-section-heading">
                          <div>
                            <h2>{{ partNames[activePart] }} · 官方差异</h2>
                            <p>{{ activePartDiff ? `相对官方基线共 ${activePartDiff.changes.length} 处字段变动` : '当前板块与官方基线完全一致' }}</p>
                          </div>
                          <button v-if="workspace.parts[activePart]?.modified" class="text-button" :disabled="busy || saving" @click="revert([activePart])">
                            还原此板块
                          </button>
                        </div>
                        <div v-if="!activePartDiff" class="override-proof-empty">
                          <strong>本板块暂无差异</strong>
                          <p>在「正文」中编辑后，这里会实时展示相对官方基线的字段差异。</p>
                        </div>
                        <div v-else>
                          <div v-for="(change, idx) in activePartDiff.changes.slice(0, 40)" :key="idx" class="override-diff-change">
                            <code>{{ change.path }}</code>
                            <del>- {{ displayValue(change.before) }}</del>
                            <ins>+ {{ displayValue(change.after) }}</ins>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                  <div class="override-carousel-pagination">
                    <span class="override-carousel-caption" aria-live="polite">{{ reviewSlides[reviewSlide] }}</span>
                    <div class="override-carousel-dots" role="tablist" aria-label="切换修订视图" @keydown="navigateReviewSlides">
                      <button
                        v-for="(label, index) in reviewSlides"
                        :id="`override-review-dot-${index}`"
                        :key="label"
                        type="button"
                        role="tab"
                        :aria-label="label"
                        :title="label"
                        :aria-selected="reviewSlide === index"
                        :aria-controls="`override-review-slide-${index}`"
                        :tabindex="reviewSlide === index ? 0 : -1"
                        :class="{ active: reviewSlide === index }"
                        @click="selectReviewSlide(index)"
                      >
                        <span aria-hidden="true"></span>
                      </button>
                    </div>
                  </div>
                </div>

                <div v-else class="override-editor-scroll">
                  <div
                    v-if="!livePartDiffs.length && !(workspace.answer_diffs?.length) && !(workspace.media_diffs?.length)"
                    class="override-proof-empty"
                  >
                    <strong>当前整卷与官方基线完全一致</strong>
                    <p>在「试卷正文」「答案解析」「听力音频」或「元信息与资源」中修改后，这里会汇总所有官方差异。</p>
                  </div>

                  <div v-else class="override-diff-list">
                    <article v-for="item in livePartDiffs" :key="'part-' + item.part" class="override-diff-card">
                      <div class="override-diff-card-head">
                        <div class="override-diff-card-main">
                          <span class="override-status status-amber">修改</span>
                          <span class="override-diff-cat">试卷数据</span>
                          <strong class="override-diff-mod">{{ item.label }}</strong>
                          <span class="override-diff-meta">{{ item.changes.length }} 处变动</span>
                          <span class="override-status" :class="item.unsaved ? 'status-amber' : 'status-blue'">
                            {{ item.unsaved ? '未保存' : '已保存' }}
                          </span>
                        </div>
                        <div class="override-diff-card-actions">
                          <button class="text-button" @click="jumpToEditPart(item.part)">编辑此板块</button>
                          <button v-if="item.savedModified" class="text-button" :disabled="busy || saving" @click="revert([item.part])">还原官方</button>
                        </div>
                      </div>
                    </article>

                    <article v-for="ad in workspace.answer_diffs || []" :key="'ans-' + ad.unit_id" class="override-diff-card">
                      <div class="override-diff-card-head">
                        <div class="override-diff-card-main">
                          <span
                            class="override-status"
                            :class="ad.change_type === 'added' ? 'status-green' : ad.change_type === 'removed' ? 'status-red' : 'status-amber'"
                          >
                            {{ ad.change_type === 'added' ? '新增' : ad.change_type === 'removed' ? '删除' : '修改' }}
                          </span>
                          <span class="override-diff-cat">答案数据</span>
                          <strong class="override-diff-mod">{{ ad.label.replace(/答案$/, '') }}</strong>
                          <span v-if="ad.change_type === 'modified'" class="override-diff-meta">{{ ad.change_count }} 处变动</span>
                        </div>
                        <div class="override-diff-card-actions">
                          <button class="text-button" @click="answerOverride.activeUnitId = ad.unit_id; switchTab('answers')">前往答案解析</button>
                        </div>
                      </div>
                    </article>

                    <article v-for="md in workspace.media_diffs || []" :key="'media-' + md.media_type" class="override-diff-card">
                      <div class="override-diff-card-head">
                        <div class="override-diff-card-main">
                          <span
                            class="override-status"
                            :class="md.change_type === 'added' ? 'status-green' : md.change_type === 'removed' ? 'status-red' : 'status-amber'"
                          >
                            {{ md.change_type === 'added' ? '新增' : md.change_type === 'removed' ? '删除' : '修改' }}
                          </span>
                          <span class="override-diff-cat">{{ md.label }}</span>
                          <span v-if="md.after?.filename || md.before?.filename" class="override-diff-meta">
                            {{ md.after?.filename || md.before?.filename }}
                          </span>
                        </div>
                        <div class="override-diff-card-actions">
                          <button class="text-button" @click="switchTab(md.media_type === 'audio' ? 'audio' : 'metadata')">
                            {{ md.media_type === 'audio' ? '前往听力音频' : '前往资源管理' }}
                          </button>
                        </div>
                      </div>
                    </article>
                  </div>
                </div>
              </div>
            </div>

            <footer class="override-editor-footer">
              <label class="override-edit-note">
                <span class="sr-only">修订说明</span>
                <input v-model="note" placeholder="修订说明（可选，例如：修正第 48 题选项拼写）" aria-label="修订说明" />
              </label>
              <span class="override-footer-issues" :class="{ ok: !formatIssues.length && !structureIssues.length }">
                {{
                  formatIssues.length
                    ? `${formatIssues.length} 项格式提示`
                    : structureIssues.length
                      ? `${structureIssues.length} 项结构提示`
                      : '格式与结构检查通过'
                }}
              </span>
              <span class="override-footer-spacer"></span>
              <button v-if="dirty" class="secondary-button" :disabled="saving || busy" @click="discardUnsaved">放弃未保存修改</button>
              <button class="primary-button" :disabled="saving || busy || (!dirty && !workspace.local_modified)" @click="save">
                <Icon name="check" />{{ saving ? '正在保存…' : '保存修订' }}
              </button>
            </footer>
          </template>
        </template>
      </template>
    </div>

    <!-- 右侧对照与报错专栏 -->
    <section v-if="workspace" class="override-source-column" aria-label="原始资料对照与报错面板">
      <div class="override-source-heading">
        <div class="override-source-tabs" role="tablist" aria-label="右侧对照视图" @keydown="navigateSource">
          <template v-if="tab === 'answers'">
            <button id="override-source-tab-answer_pdf" role="tab" :aria-selected="sourceView === 'answer_pdf'" :class="{ active: sourceView === 'answer_pdf' }" @click="sourceView = 'answer_pdf'">
              答案 PDF
            </button>
            <button id="override-source-tab-answer_material" role="tab" :aria-selected="sourceView === 'answer_material'" :class="{ active: sourceView === 'answer_material' }" @click="sourceView = 'answer_material'">
              题目原文
            </button>
            <button id="override-source-tab-answer_patches" role="tab" :aria-selected="sourceView === 'answer_patches'" :class="{ active: sourceView === 'answer_patches' }" @click="showAnswerPatches">
              社区补丁（{{ partPatches.answerPatchCount }}）
            </button>
            <button id="override-source-tab-answer_feedback" role="tab" :aria-selected="sourceView === 'answer_feedback'" :class="{ active: sourceView === 'answer_feedback' }" @click="sourceView = 'answer_feedback'">
              答案报错
            </button>
          </template>
          <template v-else-if="tab === 'audio'">
            <button id="override-source-tab-listening_ref" role="tab" :aria-selected="sourceView === 'listening_ref'" :class="{ active: sourceView === 'listening_ref' }" @click="sourceView = 'listening_ref'">
              听力试题
            </button>
            <button id="override-source-tab-pdf" role="tab" :aria-selected="sourceView === 'pdf'" :class="{ active: sourceView === 'pdf' }" @click="showPdf">
              原始 PDF
            </button>
            <button id="override-source-tab-audio_feedback" role="tab" :aria-selected="sourceView === 'audio_feedback'" :class="{ active: sourceView === 'audio_feedback' }" @click="sourceView = 'audio_feedback'">
              音频报错
            </button>
          </template>
          <template v-else-if="tab === 'metadata'">
            <button id="override-source-tab-pdf" role="tab" :aria-selected="sourceView === 'pdf'" :class="{ active: sourceView === 'pdf' }" @click="showPdf">
              原始 PDF
            </button>
            <button id="override-source-tab-metadata_feedback" role="tab" :aria-selected="sourceView === 'metadata_feedback'" :class="{ active: sourceView === 'metadata_feedback' }" @click="sourceView = 'metadata_feedback'">
              元信息报错
            </button>
          </template>
          <template v-else>
            <button id="override-source-tab-pdf" role="tab" :aria-selected="sourceView === 'pdf'" :class="{ active: sourceView === 'pdf' }" @click="showPdf">
              原始 PDF
            </button>
            <button id="override-source-tab-draft" role="tab" :aria-selected="sourceView === 'draft'" :class="{ active: sourceView === 'draft' }" @click="showDraft">
              修订预览
            </button>
            <button id="override-source-tab-patches" role="tab" :aria-selected="sourceView === 'patches'" :class="{ active: sourceView === 'patches' }" @click="showPatches">
              社区补丁（{{ partPatches.partPatchCount }}）
            </button>
            <button id="override-source-tab-feedback" role="tab" :aria-selected="sourceView === 'feedback'" :class="{ active: sourceView === 'feedback' }" @click="showFeedback">
              内容报错
            </button>
          </template>
        </div>

        <div class="override-source-actions">
          <template v-if="sourceView === 'pdf'">
            <button
              type="button"
              class="secondary-button override-pdf-report-btn"
              :class="{ 'override-tool-active': leftMode === 'pdf_feedback' && pdfFeedback.pdfKind === 'exam_pdf' }"
              :aria-pressed="leftMode === 'pdf_feedback' && pdfFeedback.pdfKind === 'exam_pdf'"
              title="在左侧容器显示原卷 PDF 报错表单，并在右侧 PDF 上框选报错位置"
              @click="togglePdfFeedback('exam_pdf')"
            >
              <Icon name="flag" />PDF 报错
            </button>
            <button
              type="button"
              class="secondary-button mod-pdf-action-btn"
              :disabled="mediaBusy"
              :title="workspace.has_exam_pdf ? '上传本地原卷 PDF 替换当前文件' : '导入本地原卷 PDF'"
              @click="quickExamPdfInput?.click()"
            >
              <Icon name="upload" />{{ workspace.has_exam_pdf ? '替换' : '导入' }}
            </button>
            <button
              v-if="workspace.media_layers?.exam_pdf === 'local'"
              type="button"
              class="text-button"
              :disabled="mediaBusy"
              @click="revertLocalMedia('exam_pdf')"
            >
              还原官方
            </button>
            <a v-if="workspace.has_exam_pdf" :href="sourceUrl" target="_blank" rel="noopener" class="pdf-open">
              打开<Icon name="arrow" />
            </a>
          </template>

          <template v-else-if="sourceView === 'answer_pdf'">
            <button
              type="button"
              class="secondary-button override-pdf-report-btn"
              :class="{ 'override-tool-active': leftMode === 'pdf_feedback' && pdfFeedback.pdfKind === 'answer_pdf' }"
              :aria-pressed="leftMode === 'pdf_feedback' && pdfFeedback.pdfKind === 'answer_pdf'"
              title="在左侧容器显示答案 PDF 报错表单，并在右侧 PDF 上框选报错位置"
              @click="togglePdfFeedback('answer_pdf')"
            >
              <Icon name="flag" />答案 PDF 报错
            </button>
            <button
              type="button"
              class="secondary-button mod-pdf-action-btn"
              :disabled="mediaBusy"
              @click="quickAnswerPdfInput?.click()"
            >
              <Icon name="upload" />{{ workspace.has_answer_pdf ? '替换' : '导入' }}
            </button>
            <button
              v-if="workspace.media_layers?.answer_pdf === 'local'"
              type="button"
              class="text-button"
              :disabled="mediaBusy"
              @click="revertLocalMedia('answer_pdf')"
            >
              还原官方
            </button>
            <a v-if="workspace.has_answer_pdf" :href="answerPdfUrl" target="_blank" rel="noopener" class="pdf-open">
              打开<Icon name="arrow" />
            </a>
          </template>

          <button v-else-if="sourceView === 'draft'" class="text-button" :disabled="previewLoading || busy || saving" @click="refreshPreview">
            {{ previewLoading ? '正在更新…' : '刷新预览' }}
          </button>
          <button v-else-if="sourceView === 'feedback'" class="text-button" @click="cancelContentFeedback">
            取消报错
          </button>
          <button class="secondary-button override-mobile-source-toggle" @click="showSource = false">
            {{ leftMode === 'pdf_feedback' ? '返回 PDF 报错表单' : '返回左侧工作区' }}
          </button>
        </div>
      </div>

      <!-- PDF 报错框选提示条（同时支持原卷 PDF 与答案 PDF） -->
      <div
        v-if="
          leftMode === 'pdf_feedback' &&
          ((pdfFeedback.pdfKind === 'exam_pdf' && sourceView === 'pdf' && workspace.has_exam_pdf) ||
            (pdfFeedback.pdfKind === 'answer_pdf' && sourceView === 'answer_pdf' && workspace.has_answer_pdf))
        "
        class="pdf-feedback-bar"
      >
        <div class="pdf-feedback-bar-head">
          <span>
            <strong>{{ pdfFeedback.kindLabel }} 报错定位模式</strong>：在下方 PDF 上拖拽框选出错位置，自动识别页码并生成截图
          </span>
          <div class="pdf-feedback-bar-actions">
            <span v-if="pdfFeedback.capturing" class="pdf-feedback-chip">正在生成截图…</span>
            <span v-else-if="pdfFeedback.captureRegions.length" class="pdf-feedback-chip">
              已框选第 {{ pdfFeedback.captureRegions[0].page }} 页
            </span>
            <button
              v-if="pdfFeedback.captureRegions.length || pdfFeedback.screenshotUrl"
              type="button"
              class="text-button"
              :disabled="pdfFeedback.busy"
              @click="pdfFeedback.clearCapture"
            >
              清除选区
            </button>
            <button type="button" class="secondary-button" :disabled="pdfFeedback.busy" @click="cancelPdfFeedback">
              取消报错
            </button>
          </div>
        </div>
      </div>

      <!-- 原卷 PDF 截图提取条 -->
      <div v-if="regionExtract.active && sourceView === 'pdf' && workspace.has_exam_pdf" class="region-extract-bar">
        <div class="region-extract-head">
          <span>在原卷 PDF 上拖拽框选<strong>「{{ partNames[activePart] }}」</strong>（支持跨页多次框选，按框选顺序合并提取）</span>
          <div class="region-extract-controls">
            <select v-model="regionExtract.strategy" aria-label="截图提取方式" :disabled="regionExtract.busy">
              <option value="rapidocr">RapidOCR 识别（默认）</option>
              <option value="pymupdf">仅 PDF 文字</option>
            </select>
            <button type="button" class="primary-button" :disabled="regionExtract.busy || !regionExtract.regions.length" @click="regionExtract.run">
              {{ regionExtract.busy ? '正在提取…' : `开始提取（${regionExtract.regions.length}）` }}
            </button>
            <button v-if="regionExtract.regions.length" type="button" class="text-button" :disabled="regionExtract.busy" @click="regionExtract.clearRegions">清空</button>
            <button type="button" class="secondary-button" :disabled="regionExtract.busy" @click="regionExtract.close">退出截图</button>
          </div>
        </div>
        <div v-if="regionExtract.regions.length" class="region-chip-list">
          <span v-for="(item, index) in regionExtract.regions" :key="index" class="region-chip">
            #{{ index + 1 }} 第 {{ item.page }} 页
            <button type="button" :aria-label="`删除选区 ${index + 1}`" :disabled="regionExtract.busy" @click="regionExtract.removeRegion(index)">×</button>
          </span>
        </div>
        <div v-if="regionExtract.result" class="region-extract-result">
          <div class="region-extract-result-head">
            <strong>提取结果 · Markdown（{{ regionExtract.result.regions_count }} 个选区 · {{ regionExtract.result.extractor }}）</strong>
            <div class="region-extract-result-head-actions">
              <button v-if="regionExtract.result.markdown" type="button" class="secondary-button" @click="regionExtract.copyMarkdown">
                {{ regionExtract.copied ? '✓ 已复制' : '复制 Markdown' }}
              </button>
              <button type="button" class="text-button" @click="regionExtract.clearResult">收起结果</button>
            </div>
          </div>
          <pre v-if="regionExtract.result.markdown" class="region-extract-preview">{{ regionExtract.result.markdown }}</pre>
          <p v-else class="override-help">所选区域未识别到文字内容，可调整框选范围或切换提取方式重试。</p>
          <details v-if="regionExtract.result.raw_text && regionExtract.result.raw_text.trim() !== regionExtract.result.markdown.trim()" class="region-extract-raw">
            <summary>查看原始提取文本</summary>
            <pre class="region-extract-preview">{{ regionExtract.result.raw_text }}</pre>
          </details>
          <div class="region-extract-result-actions">
            <button type="button" class="primary-button" :disabled="!regionExtract.result.markdown" @click="regionExtract.copyMarkdown">
              {{ regionExtract.copied ? '✓ 已复制 Markdown' : '复制 Markdown' }}
            </button>
            <button type="button" class="secondary-button" :disabled="!regionExtract.result.data || busy || saving" @click="applyRegionReplace">替换当前板块</button>
            <button type="button" class="secondary-button" :disabled="!regionExtract.result.markdown || busy || saving" @click="applyRegionAppend">
              追加到正文末尾
            </button>
            <button type="button" class="text-button" @click="regionExtract.clearResult">继续框选</button>
          </div>
        </div>
      </div>

      <!-- 右侧视图 1：原始 PDF -->
      <div v-show="sourceView === 'pdf'" id="override-source-pdf" class="override-source-pane" role="tabpanel">
        <PdfViewer
          v-if="workspace.has_exam_pdf"
          :url="sourceUrl"
          :initial-page="workspace.metadata?.page_start || 1"
          :capture-mode="pdfCaptureMode && sourceView === 'pdf'"
          :capture-regions="pdfCaptureRegions"
          controls-at-bottom
          @add-region="handlePdfAddRegion"
          @remove-region="handlePdfRemoveRegion"
        />
        <div v-else class="override-empty">
          <h2>尚未挂载原卷 PDF</h2>
          <p>可直接导入本地原卷 PDF 文件，或切换「修订预览」查看排版效果。</p>
          <div class="override-empty-actions">
            <button class="primary-button" type="button" :disabled="mediaBusy" @click="quickExamPdfInput?.click()">
              <Icon name="upload" />导入本地原卷 PDF
            </button>
            <button class="secondary-button" type="button" @click="showDraft">查看修订预览</button>
          </div>
        </div>
      </div>

      <!-- 右侧视图 2：修订预览 -->
      <div v-show="sourceView === 'draft'" id="override-source-draft" class="override-draft-preview" role="tabpanel" :aria-busy="previewLoading">
        <div v-if="!preview" class="override-empty" role="status">
          <h2>{{ previewLoading ? '正在生成修订预览…' : '暂无修订预览' }}</h2>
          <p>预览会实时渲染当前编辑区中的整份试卷内容。</p>
        </div>
        <PreviewPaper v-else :preview="preview" />
      </div>

      <!-- 右侧视图 3：当前板块社区补丁 -->
      <div v-show="sourceView === 'patches'" id="override-source-patches" class="override-source-pane" role="tabpanel">
        <PartPatchesPanel
          :exam-title="workspace.title"
          :part-label="partNames[activePart]"
          :active-part="activePart"
          :patches="partPatches.partPatches"
          :active-detail="partPatches.activeDetail"
          :loading="partPatches.loading"
          :detail-loading="partPatches.detailLoading"
          :busy="partPatches.busy"
          :error="partPatches.error"
          :notice="partPatches.notice"
          @refresh="partPatches.loadExamPatches()"
          @select="partPatches.openDetail"
          @apply="partPatches.applyPartPatch"
          @revert="partPatches.revertPatch"
          @close="closePatches"
        />
      </div>

      <!-- 右侧视图 4：正文内容报错 -->
      <div v-show="sourceView === 'feedback'" id="override-source-feedback" class="override-source-pane" role="tabpanel">
        <ContentFeedbackPanel
          :exam-title="workspace.title"
          :exam-version="workspace.official_version || `v${workspace.official_revision}`"
          :has-exam-pdf="Boolean(workspace.has_exam_pdf)"
          :active-part="activePart"
          :part-key="contentFeedback.partKey"
          :part-options="contentFeedback.partOptions"
          :subtype-code="contentFeedback.subtypeCode"
          :subtypes="contentFeedback.subtypes"
          :active-subtype="contentFeedback.activeSubtype"
          :question-no="contentFeedback.questionNo"
          :original-text="contentFeedback.originalText"
          :suggested-text="contentFeedback.suggestedText"
          :description="contentFeedback.description"
          :selection-anchor="contentFeedback.selectionAnchor"
          :capture-pulse="contentFeedback.capturePulse"
          :include-pdf-issue="contentFeedback.includePdfIssue"
          :pdf-subtype-code="contentFeedback.pdfSubtypeCode"
          :pdf-subtypes="contentFeedback.pdfSubtypes"
          :active-pdf-subtype="contentFeedback.activePdfSubtype"
          :pdf-page-number="contentFeedback.pdfPageNumber"
          :pdf-description="contentFeedback.pdfDescription"
          :similar="contentFeedback.similar"
          :requires-description="contentFeedback.requiresDescription"
          :requires-pdf-description="contentFeedback.requiresPdfDescription"
          :touched-content="contentFeedback.touched.content"
          :touched-pdf="contentFeedback.touched.pdf"
          :content-validation-error="contentFeedback.contentValidationError"
          :pdf-validation-error="contentFeedback.pdfValidationError"
          :can-submit="contentFeedback.canSubmit"
          :busy="contentFeedback.busy"
          :error="contentFeedback.error"
          :notice="contentFeedback.notice"
          :submitted-tickets="contentFeedback.submittedTickets"
          :partial-content-ticket="contentFeedback.partialContentTicket"
          @update:part-key="contentFeedback.partKey = $event"
          @update:subtype-code="contentFeedback.subtypeCode = $event"
          @update:question-no="contentFeedback.questionNo = $event"
          @update:original-text="contentFeedback.originalText = $event"
          @update:suggested-text="contentFeedback.suggestedText = $event"
          @update:description="contentFeedback.description = $event"
          @update:include-pdf-issue="contentFeedback.includePdfIssue = $event"
          @update:pdf-subtype-code="contentFeedback.pdfSubtypeCode = $event"
          @update:pdf-page-number="contentFeedback.pdfPageNumber = $event"
          @update:pdf-description="contentFeedback.pdfDescription = $event"
          @blur-content="contentFeedback.touched.content = true"
          @blur-pdf="contentFeedback.touched.pdf = true"
          @clear-selection="contentFeedback.clearSelection"
          @upvote="contentFeedback.upvote"
          @submit="contentFeedback.submit"
          @reset="contentFeedback.resetForm(true)"
          @cancel="cancelContentFeedback"
          @close="closeContentFeedback"
        />
      </div>

      <!-- 右侧视图 4：答案 PDF -->
      <div v-if="sourceView === 'answer_pdf'" id="override-source-answer_pdf" class="override-source-pane" role="tabpanel">
        <PdfViewer
          v-if="workspace.has_answer_pdf"
          :url="answerPdfUrl"
          :capture-mode="pdfCaptureMode && sourceView === 'answer_pdf'"
          :capture-regions="pdfCaptureRegions"
          controls-at-bottom
          @add-region="handlePdfAddRegion"
          @remove-region="handlePdfRemoveRegion"
        />
        <div v-else class="override-empty">
          <h2>尚未挂载答案 PDF</h2>
          <p>可以直接在此导入本地答案解析 PDF，或切换上方「题目原文」核对答案。</p>
          <div class="override-empty-actions">
            <button class="primary-button" type="button" :disabled="mediaBusy" @click="quickAnswerPdfInput?.click()">
              <Icon name="upload" />导入本地答案 PDF
            </button>
            <button class="secondary-button" type="button" @click="sourceView = 'answer_material'">查看题目原文</button>
          </div>
        </div>
      </div>

      <!-- 右侧视图 5：题目原文对照 -->
      <div v-if="sourceView === 'answer_material'" class="override-source-pane" role="tabpanel">
        <OverrideReferencePane
          mode="answer_material"
          :unit="answerOverride.activeUnit"
          :answer-content="answerOverride.activeParse.value ?? answerOverride.activeDocument?.result ?? null"
        />
      </div>

      <!-- 右侧视图 6：答案社区补丁 -->
      <div v-if="sourceView === 'answer_patches'" id="override-source-answer_patches" class="override-source-pane" role="tabpanel">
        <PartPatchesPanel
          mode="answer"
          :exam-title="workspace.title"
          :part-label="answerOverride.activeUnit?.title || partNames[activePart]"
          :active-part="answerOverride.activeUnit?.part || activePart"
          :active-unit-id="answerOverride.activeUnit?.id"
          :patches="partPatches.answerPatches"
          :active-detail="partPatches.activeDetail"
          :loading="partPatches.loading"
          :detail-loading="partPatches.detailLoading"
          :busy="partPatches.busy"
          :error="partPatches.error"
          :notice="partPatches.notice"
          @refresh="partPatches.loadExamPatches()"
          @select="partPatches.openDetail"
          @apply="partPatches.applyAnswerPatch"
          @revert="partPatches.revertPatch"
          @close="closeAnswerPatches"
        />
      </div>

      <!-- 右侧视图 7：答案报错 -->
      <div v-if="sourceView === 'answer_feedback'" class="override-source-pane" role="tabpanel">
        <AnswerFeedbackPanel
          :exam-id="workspace.exam_id"
          :exam-title="workspace.title"
          :exam-version="workspace.official_version || `v${workspace.official_revision}`"
          :has-answer-pdf="Boolean(workspace.has_answer_pdf)"
          :active-part="answerOverride.activeUnit?.part || activePart"
          :selection="answerSelection"
          @cancel="sourceView = workspace.has_answer_pdf ? 'answer_pdf' : 'answer_material'"
          @close="sourceView = workspace.has_answer_pdf ? 'answer_pdf' : 'answer_material'"
        />
      </div>

      <!-- 右侧视图 7：听力试题对照 -->
      <div v-if="sourceView === 'listening_ref'" class="override-source-pane" role="tabpanel">
        <OverrideReferencePane mode="listening" :listening-data="listeningEffectiveData" />
      </div>

      <!-- 右侧视图 8：音频报错 -->
      <div v-if="sourceView === 'audio_feedback'" class="override-source-pane" role="tabpanel">
        <AudioFeedbackPanel
          :exam-id="workspace.exam_id"
          :exam-title="workspace.title"
          :exam-version="workspace.official_version || `v${workspace.official_revision}`"
          :has-audio="Boolean(workspace.has_audio)"
          :current-time-sec="audioCurrentTime"
          @cancel="sourceView = 'listening_ref'"
          @close="sourceView = 'listening_ref'"
        />
      </div>

      <!-- 右侧视图 9：元信息报错 -->
      <div v-if="sourceView === 'metadata_feedback'" class="override-source-pane" role="tabpanel">
        <MetadataFeedbackPanel
          :exam-id="workspace.exam_id"
          :exam-title="workspace.title"
          :exam-version="workspace.official_version || `v${workspace.official_revision}`"
          @cancel="showPdf"
          @close="showPdf"
        />
      </div>
    </section>

    <!-- 发布社区补丁弹窗（按题目类型拆分试卷补丁与答案补丁） -->
    <div v-if="publishModalOpen" class="override-modal-backdrop" @click.self="closePublishPatchModal">
      <div class="override-modal" role="dialog" aria-modal="true" aria-labelledby="publish-patch-title">
        <div class="override-modal-head">
          <div>
            <h2 id="publish-patch-title">发布社区补丁</h2>
            <p class="small muted">按题目类型勾选要分享的本地修订；正文与答案将自动拆分为「试卷补丁」与「答案补丁」免审入池。</p>
          </div>
          <button type="button" class="text-button" :disabled="publishSubmitting" @click="closePublishPatchModal">关闭</button>
        </div>

        <div v-if="publishLoading" class="override-modal-body">
          <span class="spinner"></span> 正在扫描本地修改与防重复校验…
        </div>

        <div v-else-if="publishPreview" class="override-modal-body">
          <div class="override-modal-section">
            <div class="override-modal-sec-title">试卷补丁（正文与题目）</div>
            <div v-if="!publishPreview.exam_parts.length" class="small muted">当前试卷正文暂无相对官方的本地修改。</div>
            <div v-else class="override-modal-check-list">
              <label
                v-for="item in publishPreview.exam_parts"
                :key="`ep-${item.part}`"
                class="override-modal-check-row"
                :class="{ disabled: item.already_submitted }"
              >
                <input
                  type="checkbox"
                  :disabled="item.already_submitted || publishSubmitting"
                  :checked="selectedExamPatchParts.includes(item.part)"
                  @change="toggleExamPatchPart(item.part)"
                />
                <span class="override-modal-check-main">
                  <strong>{{ item.label }}</strong>
                  <span class="small muted">{{ item.summary || `变更 ${item.change_count} 处` }}</span>
                </span>
                <span v-if="item.already_submitted" class="override-diff-badge">已上传相同补丁</span>
              </label>
            </div>
          </div>

          <div class="override-modal-section">
            <div class="override-modal-sec-title">答案补丁（解析与参考答案）</div>
            <div v-if="!publishPreview.answer_parts.length" class="small muted">当前试卷答案暂无相对官方的本地修订。</div>
            <div v-else class="override-modal-check-list">
              <label
                v-for="item in publishPreview.answer_parts"
                :key="`ap-${item.part}`"
                class="override-modal-check-row"
                :class="{ disabled: item.already_submitted }"
              >
                <input
                  type="checkbox"
                  :disabled="item.already_submitted || publishSubmitting"
                  :checked="selectedAnswerPatchParts.includes(item.part)"
                  @change="toggleAnswerPatchPart(item.part)"
                />
                <span class="override-modal-check-main">
                  <strong>{{ item.label }}</strong>
                  <span class="small muted">{{ item.summary || `变更 ${item.change_count} 项` }}</span>
                </span>
                <span v-if="item.already_submitted" class="override-diff-badge">已上传相同补丁</span>
              </label>
            </div>
          </div>

          <div v-if="selectedExamPatchParts.length && selectedAnswerPatchParts.length" class="override-modal-tip">
            已同时勾选正文与答案，提交时将自动拆分为 <strong>1 份试卷补丁</strong> + <strong>1 份答案补丁</strong> 分别发布。
          </div>

          <div class="override-modal-section">
            <label class="override-modal-sec-title" for="publish-patch-note">修改说明（可选）</label>
            <textarea
              id="publish-patch-note"
              v-model="publishNote"
              class="override-modal-textarea"
              rows="2"
              placeholder="简述修改依据或修正内容（系统会自动校验安全与去重）"
              :disabled="publishSubmitting"
            ></textarea>
          </div>

          <div class="override-modal-section">
            <label class="override-modal-check-row" style="margin:0">
              <input
                type="checkbox"
                v-model="alsoSubmitToReview"
                :disabled="publishSubmitting"
              />
              <span class="override-modal-check-main">
                <strong>同时投稿至官方审核队列</strong>
                <span class="small muted">勾选后将额外生成投稿记录，显示在「投稿贡献 → 我的投稿」中，审核通过后合入官方题库；不勾选则仅免审进入「社区补丁」。</span>
              </span>
            </label>
          </div>

          <div v-if="publishError" class="override-modal-error">{{ publishError }}</div>
        </div>

        <div class="override-modal-foot">
          <button type="button" class="secondary-button" :disabled="publishSubmitting" @click="closePublishPatchModal">取消</button>
          <button
            type="button"
            class="primary-button"
            :disabled="publishLoading || publishSubmitting || (!selectedExamPatchParts.length && !selectedAnswerPatchParts.length)"
            @click="submitPublishPatches"
          >
            {{ publishSubmitting ? '正在校验并发布…' : '确认发布补丁' }}
          </button>
        </div>
      </div>
    </div>
  </section>
</template>

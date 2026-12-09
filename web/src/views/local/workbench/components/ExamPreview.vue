<script setup lang="ts">
import Icon from '../../../../components/Icon.vue'
import PdfViewer from './PdfViewer.vue'
import PreviewPaper from './PreviewPaper.vue'
import AnswerPreviewPane from './AnswerPreviewPane.vue'
import { partNames } from '../composables/useWorkbench'
import { useExamPreview } from '../composables/useExamPreview'
const {activeExam,selectedIds,parts,tab,includeAnswers,answerMode,pdfAvailable,submitting,previewPending,previewLoading,preview,pdfPreview,previewExams,previewExamId,sourcePdfUrl,selectTab,changePreview,submit}=useExamPreview()
</script>
<template>
  <section class="preview-panel" aria-label="试卷预览">
    <div class="preview-header"><div class="preview-title"><label for="preview-exam">预览试卷</label><select id="preview-exam" :value="previewExamId" :disabled="!previewExams.length" @change="changePreview"><option v-if="!previewExams.length" value="">请选择试卷</option><option v-for="exam in previewExams" :key="exam.id" :value="exam.id">{{exam.title}}</option></select></div><div class="preview-header-actions"><span class="preview-selection-badge">已选 <strong>{{selectedIds.length}}</strong> 套 · {{parts.length}} 个板块</span><a v-if="activeExam" class="secondary-button source-button" :href="`/api/exams/${activeExam.id}/source#page=${activeExam.page_start}`" target="_blank" rel="noopener"><Icon name="eye" />新窗口打开原卷</a></div></div>
    <div class="preview-toolbar"><div class="preview-tabs" role="tablist" aria-label="预览方式"><button id="text-preview-tab" role="tab" :aria-selected="tab==='content'" aria-controls="text-preview" :class="{active:tab==='content'}" @click="selectTab('content')">内容预览</button><button v-if="includeAnswers" id="answer-preview-tab" role="tab" :aria-selected="tab==='answers'" aria-controls="answer-preview" :class="{active:tab==='answers'}" @click="selectTab('answers')">答案阅览</button><button id="pdf-preview-tab" role="tab" :aria-selected="tab==='layout'" aria-controls="pdf-preview" :class="{active:tab==='layout'}" @click="selectTab('layout')">实际排版</button><button id="source-preview-tab" role="tab" :aria-selected="tab==='source'" aria-controls="source-preview" :class="{active:tab==='source'}" @click="selectTab('source')">原始 PDF</button></div></div>
    <Transition name="panel-fade" mode="out-in">
      <AnswerPreviewPane v-if="tab==='answers'" key="answers" id="answer-preview" :exam-id="previewExamId" :parts="parts" :answer-mode="answerMode" />
      <div v-else-if="tab==='source'" key="source" id="source-preview" class="pdf-preview" role="tabpanel" aria-labelledby="source-preview-tab"><PdfViewer v-if="activeExam&&activeExam.has_exam_pdf!==false" :url="sourcePdfUrl" :initial-page="activeExam.page_start||1" controls-at-bottom /><div v-else class="preview-empty"><Icon name="file" /><h3>{{activeExam?'尚未挂载原始 PDF':'选择试卷后查看原始 PDF'}}</h3><p>{{activeExam?'该试卷暂未关联原卷 PDF 文件，可切换至“内容预览”或“实际排版”。':'返回试卷库选择一套试卷即可预览。'}}</p></div></div>
      <div v-else-if="previewLoading" key="loading" class="preview-empty"><span class="spinner"></span><p>正在加载内容</p></div>
      <div v-else-if="tab==='layout'" key="layout" id="pdf-preview" class="pdf-preview" role="tabpanel" aria-labelledby="pdf-preview-tab"><PdfViewer v-if="pdfPreview" :url="pdfPreview" controls-at-bottom /><div v-else class="preview-empty"><span v-if="previewPending||submitting" class="spinner"></span><Icon v-else name="file" /><h3>{{previewPending||submitting?'正在生成真实排版':!pdfAvailable?'未检测到 PDF 转换组件':!parts.length?'请先选择导出板块':'查看真实的导出版式'}}</h3><p>{{previewPending||submitting?'生成完成后将自动显示，可在任务面板查看进度。':!pdfAvailable?'请安装 Microsoft Word 或 LibreOffice 后重试。':!parts.length?'请在左侧勾选至少一个板块。':'未能自动生成排版预览。'}}</p><button v-if="!previewPending&&!submitting&&activeExam&&parts.length&&pdfAvailable" type="button" class="secondary-button" @click="submit(true)">重新生成排版预览</button></div></div>
      <div v-else-if="preview?.layout_blocks.length&&parts.length" key="content" id="text-preview" class="content-preview" role="tabpanel" aria-labelledby="text-preview-tab" tabindex="0" aria-label="试卷内容滚动区域"><PreviewPaper :preview="preview" /></div>
      <div v-else key="empty" class="preview-empty"><Icon name="book" /><h3>选择试卷和板块，查看内容</h3><p>缺失板块会在导出前提示，可返回试卷库调整选择。</p></div>
    </Transition>
    <div class="preview-footnote"><span>{{tab==='answers'?'答案阅览仅展示当前勾选模块对应的结构化答案数据（导出时同样仅导出答案数据，不含答案 PDF）。':tab==='source'?'当前展示真题原始 PDF，可使用下方工具栏缩放或跳转页码。':tab==='layout'?'PDF 可连续滚动，使用下方工具栏调整缩放或跳转页码。':'内容预览保留题目与表格结构，实际分页以排版预览为准。'}}</span><div class="selected-part-tags"><span v-for="part in parts" :key="part">{{partNames[part]}}</span></div></div>
  </section>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { ref } from 'vue'
import Icon from '../../../components/Icon.vue'
import ExportSettings from './components/ExportSettings.vue'
import ExamPreview from './components/ExamPreview.vue'
import { useWorkbenchContext } from './composables/useWorkbench'
const {selectedIds,parts,submitting,canExport,submit,busyJobs,exportOmissions,filledCount,remainingCount}=useWorkbenchContext()
const mobilePanel=ref<'settings'|'preview'>('settings')
</script>
<template>
  <section class="workspace-page export-page" aria-labelledby="export-title">
    <div class="page-heading"><div><h1 id="export-title">配置与导出</h1><p>挑选内容、调整版式，在右侧核对导出效果。</p></div></div>
    <div class="mobile-panel-switch" role="group" aria-label="小屏显示区域"><button :class="{active:mobilePanel==='settings'}" :aria-pressed="mobilePanel==='settings'" @click="mobilePanel='settings'">导出设置</button><button :class="{active:mobilePanel==='preview'}" :aria-pressed="mobilePanel==='preview'" @click="mobilePanel='preview'">查看预览</button></div>
    <div class="export-workspace"><ExportSettings :class="{'mobile-hidden':mobilePanel!=='settings'}" /><ExamPreview :class="{'mobile-hidden':mobilePanel!=='preview'}" /></div>
    <footer class="page-actionbar"><RouterLink to="/" class="secondary-button back-button"><Icon name="arrow" />返回选择</RouterLink><div class="export-footer"><span v-if="exportOmissions.length" class="small">补全 {{filledCount}} 个 · 保留省略说明 {{remainingCount}} 个</span><span v-else-if="busyJobs.length" class="muted small">{{busyJobs.length}} 个任务处理中</span><span v-else class="muted small">完成后在“导出任务”下载</span><button class="primary-button" :disabled="!canExport" @click="submit()"><Icon name="download" />{{submitting?'正在提交…':`导出 ${selectedIds.length||''} ${selectedIds.length?'套试卷':'所选内容'}`}}</button></div></footer>
  </section>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import type { Exam } from '../../../api/types'
import Icon from '../../../components/Icon.vue'
import ExamFilters from './components/ExamFilters.vue'
import ExamTable from './components/ExamTable.vue'
import AvailabilityLegend from './components/AvailabilityLegend.vue'
import ListeningPlayer from './components/ListeningPlayer.vue'
import './styles/availability.css'
import { useLibraryPage } from './composables/useLibraryPage'
const player=ref<{open:(exam:Exam)=>Promise<void>}|null>(null)
const {exams,level,counts,years,selectedYears,selectedIds,query,status,visible,selected,allSelected,activeExam,loading,practiceSummary,toggleYear,toggleExam,toggleAll,refresh,viewExam,viewAnswers,practiceExam,editLocalExam,continueToExport}=useLibraryPage()
</script>
<template>
  <section class="workspace-page library-page" aria-labelledby="library-title">
    <div class="page-heading">
      <div><h1 id="library-title">选择试卷</h1><p>按年份挑选真题，支持多套试卷一起导出。</p></div>
      <span class="catalogue-total">{{level==='cet4'?'四级':'六级'}}已收录 <strong>{{counts[level]}}</strong> 套</span>
    </div>
    <div class="library-workspace">
      <ExamFilters :level="level" :counts="counts" :years="years" :selected-years="selectedYears" @level="level=$event" @year="toggleYear" @clear="selectedYears=[]" />
      <section class="library-panel" aria-label="试卷目录">
        <div class="library-header"><h2>历年试卷<span>{{visible.length}} 套</span></h2><button class="icon-button" aria-label="刷新试卷目录" title="刷新试卷目录" @click="refresh"><Icon name="refresh" /></button></div>
        <div class="table-toolbar"><label class="search-field"><Icon name="search" /><input v-model="query" placeholder="搜索年份、月份或套号" aria-label="搜索试卷"></label><select v-model="status" aria-label="筛选试卷状态"><option value="all">全部状态</option><option value="ready">结构完整</option><option value="review">需核对</option><option value="pending">待提取</option></select></div>
        <div class="selection-bar"><div class="selection-actions"><span>勾选导出 · 点击标题预览</span><button v-if="selectedIds.length" class="text-button" @click="selectedIds=[]">清空选择</button></div><AvailabilityLegend /></div>
        <ExamTable :items="visible" :selected-ids="selectedIds" :all-selected="allSelected" :active-id="activeExam?.id" :loading="loading" :practice-summary="practiceSummary" @select="toggleExam" @all="toggleAll" @preview="viewExam" @listen="player?.open($event)" @answers="viewAnswers" @practice="practiceExam" @override="editLocalExam" />
        <div class="library-note" style="justify-content:flex-end"><span>写 作文 · 听 听力 · A 选词填空 · B 段落匹配 · C 仔细阅读 · 译 翻译</span></div>
      </section>
    </div>
    <footer class="page-actionbar"><div class="action-summary"><strong>已选 {{selectedIds.length}} 套试卷</strong><span v-if="selectedIds.length&&!selected.every(e=>visible.some(v=>v.id===e.id))">包含当前筛选范围外的选择</span><span v-else>选择会在切换页面时保留</span></div><button class="primary-button" :disabled="!selectedIds.length" @click="continueToExport">下一步：配置与导出<Icon name="arrow" /></button></footer>
  </section>
  <ListeningPlayer ref="player" :items="exams" />
</template>

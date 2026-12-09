<script setup lang="ts">
import Icon from '../../../components/Icon.vue'
import AnswerMaterialPanel from './components/AnswerMaterial.vue'
import AnswerFullPreviewPane from './components/AnswerFullPreviewPane.vue'
import AnswerQuestion from './components/AnswerQuestion.vue'
import AnswerCarousel from './components/AnswerCarousel.vue'
import AnswerModelSettings from './components/AnswerModelSettings.vue'
import AnswerGenerationDialog from './components/AnswerGenerationDialog.vue'
import AnswerProgressDialog from './components/AnswerProgressDialog.vue'
import {useAnswersPage} from './composables/useAnswersPage'
import {useAnswerLayout} from './composables/useAnswerLayout'
import './styles/answers.css'
const state=useAnswersPage()
const {workspace,exams,units,unit,document,content,questions,question,questionIndex,answer,sentence,loading,busy,error,notice,activeRun,trackedRun,lastRun,canGenerate,canGenerateQuestion,coverage,staleNoticeVisible,settings,progressOpen,highlight,mobilePanel}=state
const layout=useAnswerLayout(unit,state.locate)
const {focused,collapsed}=layout
</script>
<template>
 <section class="workspace-page answers-page" aria-labelledby="answers-page-title">
  <header class="answers-page-heading">
   <div class="answers-page-title"><button class="icon-button" aria-label="返回试卷库" title="返回试卷库" @click="state.back"><Icon name="previous" /></button><div class="answers-title-line"><h1 id="answers-page-title">试卷答案</h1><p>{{workspace?.exam.title||'正在读取试卷…'}}</p></div></div>
   <nav v-if="unit" class="answer-unit-buttons" aria-label="切换大题材料"><button v-for="(item,i) in units" :key="item.id" :class="{active:item.id===unit.id}" :aria-pressed="item.id===unit.id" :aria-label="item.title" :title="item.title" @click="state.chooseUnit(item.id)"><span class="answer-unit-name">{{item.title.replace(' · 第 ',' ').replace(' 篇','')}}</span><span class="answer-unit-circle" aria-hidden="true">{{i+1}}</span></button></nav>
   <div class="answers-heading-actions"><label class="sr-only" for="answers-exam">切换试卷</label><select id="answers-exam" :value="workspace?.exam.id" :disabled="!exams.length" @change="state.switchExam(($event.target as HTMLSelectElement).value)"><option v-for="exam in exams" :key="exam.id" :value="exam.id">{{exam.title}}</option></select><button class="secondary-button answers-model-button" aria-label="查看模型设置" title="查看模型设置（以设置与媒体页面为准）" @click="state.openSettings"><Icon name="sliders" /><span>模型设置</span></button><AnswerGenerationDialog :workspace="workspace" :disabled="!state.canGenerateSelection.value" :busy="!!activeRun" :error="error" :reset-key="`${workspace?.exam.id}-${unit?.id}`" @generate="state.generateBatch" @open-progress="state.openProgress()" /></div>
  </header>
  <div v-if="unit" class="answers-workspace" :class="{'answers-focused':focused}">
   <div class="answers-mobile-switch"><button :class="{active:mobilePanel==='material'}" @click="mobilePanel='material'">文章与材料</button><button :class="{active:mobilePanel==='questions'}" @click="mobilePanel='questions'">题目与答案</button></div>
   <section class="answers-material-panel" :class="{'answers-mobile-hidden':mobilePanel!=='material'}" aria-label="大题材料"><AnswerMaterialPanel :unit="unit" :content="content" :highlight="highlight" /></section>
   <div class="answers-right" :class="{'answers-mobile-hidden':mobilePanel!=='questions'}">
    <Transition name="panel-fade" mode="out-in">
     <AnswerFullPreviewPane
      v-if="focused && workspace"
      key="full-preview"
      :exam-title="workspace.exam.title"
      :units="units"
      :documents="workspace.documents"
      @back="focused=false"
     />
     <AnswerCarousel v-else :key="unit.id" :unit="unit" :content="content" :answer="answer" :sentence="sentence" :can-generate="canGenerate" :stale="!!document?.stale" :stale-notice="staleNoticeVisible" :focused="focused" @focus="focused=!focused;mobilePanel='questions'" @generate="state.generate('unit')" @edit="state.openOverrideAnswers" @dismiss-stale="state.dismissStaleNotice" @locate="layout.locate" @study="state.studySentence">
      <template #question><AnswerQuestion :unit="unit" :questions="questions" :question="question" :answer="answer" :index="questionIndex" :can-generate="canGenerateQuestion" :collapsed="collapsed" @select="state.chooseQuestion" @move="state.moveQuestion" @generate="state.generate('question')" @toggle="layout.toggleQuestion" /></template>
     </AnswerCarousel>
    </Transition>
   </div>
  </div>
  <div v-else class="answers-loading"><span v-if="loading" class="spinner"></span><h2>{{loading?'正在读取题目材料':'暂时无法读取这套试卷'}}</h2><p v-if="error">{{error}}</p><button v-if="!loading" class="secondary-button" @click="state.load">重新读取</button></div>
  <footer class="answers-statusbar"><template v-if="activeRun"><span class="spinner"></span><div><strong>{{activeRun.stage}}</strong><span>{{activeRun.total?`已完成 ${activeRun.completed} / ${activeRun.total} 步`:'正在准备材料'}} · {{activeRun.model}}</span></div><progress v-if="activeRun.total" :value="activeRun.completed" :max="activeRun.total" aria-label="答案生成进度"></progress><button class="text-button" @click="state.openProgress(activeRun.id)">查看进度</button><button class="text-button" :disabled="activeRun.cancel_requested" @click="state.cancel">{{activeRun.cancel_requested?'正在停止…':'停止生成'}}</button></template><template v-else><p v-if="error||lastRun?.error" class="answer-inline-error" role="alert">{{error||lastRun?.error}}</p><p v-else-if="notice" role="status">{{notice}}</p><p v-else>{{content?`已保存 ${coverage} 条解析${document?.stale?' · 原文已修改（可按需更新）':' · AI生成，供学习参考'}`:'选择材料，生成答案和学习解析。'}}</p><button v-if="lastRun&&['partial','failed'].includes(lastRun.status)" class="text-button" @click="state.openProgress(lastRun.id)">查看详情 / 重试</button><span v-if="settings" class="answers-model-name">{{settings.model}}</span></template></footer>
  <AnswerModelSettings :state="state" />
  <AnswerProgressDialog :open="progressOpen" :run="trackedRun" :busy="busy" @close="state.closeProgress" @cancel="state.cancel" @retry="state.retryRun" />
 </section>
</template>

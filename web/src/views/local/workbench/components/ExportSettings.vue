<script setup lang="ts">
import LayoutSettings from './LayoutSettings.vue'
import CompletionSettings from './CompletionSettings.vue'
import { useWorkbenchContext,partNames } from '../composables/useWorkbench'
import type { Part } from '../../../../api/types'
const {parts,format,mode,pdfAvailable,layout,settingsTab,problems,hasMissing,allowWarnings,includeAudio,includeAnswers,answerMode,togglePart,toggleReading,resetLayout}=useWorkbenchContext()
const readingKeys:Part[]=['reading_a','reading_b','reading_c']
const mainParts:Part[]=['writing','listening','translation']
</script>
<template>
  <aside class="settings-panel" aria-label="导出设置">
    <div class="settings-tabs" role="tablist" aria-label="导出设置分类"><button id="content-settings-tab" role="tab" :aria-selected="settingsTab==='content'" aria-controls="content-settings" :class="{active:settingsTab==='content'}" @click="settingsTab='content'">内容与格式</button><button id="layout-settings-tab" role="tab" :aria-selected="settingsTab==='layout'" aria-controls="layout-settings" :disabled="format==='txt'||format==='source_pdf'" :class="{active:settingsTab==='layout'}" @click="settingsTab='layout'">排版设置</button></div>
    <div class="settings-scroll" tabindex="0" aria-label="导出设置滚动区域">
      <div v-show="settingsTab==='content'" id="content-settings" role="tabpanel" aria-labelledby="content-settings-tab">
        <h2>选择内容</h2><p class="small muted">应用到所有已选试卷，保留原题号。</p>
        <div class="part-selector"><label v-for="part in mainParts.slice(0,2)" :key="part" class="part-choice" :class="{active:parts.includes(part)}"><input type="checkbox" :checked="parts.includes(part)" @change="togglePart(part)"><span>{{partNames[part]}}</span><span class="part-en">{{part==='writing'?'Writing':'Listening'}}</span></label><div class="reading-group"><label class="part-choice"><input type="checkbox" :checked="readingKeys.every(p=>parts.includes(p))" :indeterminate="readingKeys.some(p=>parts.includes(p))&&!readingKeys.every(p=>parts.includes(p))" @change="toggleReading"><span>阅读</span><span class="part-en">Reading</span></label><div class="reading-choices"><label v-for="part in readingKeys" :key="part"><input type="checkbox" :checked="parts.includes(part)" @change="togglePart(part)">{{partNames[part]}}</label></div></div><label class="part-choice" :class="{active:parts.includes('translation')}"><input type="checkbox" :checked="parts.includes('translation')" @change="togglePart('translation')"><span>翻译</span><span class="part-en">Translation</span></label></div>
        <div class="field-label format-label">导出格式</div><div class="format-switch"><button v-for="item in ([
          {key:'txt',title:'TXT',desc:'纯文本'},
          {key:'docx',title:'Word',desc:'可编辑'},
          {key:'pdf',title:'PDF',desc:'便于打印'},
          {key:'source_pdf',title:'原始 PDF',desc:'扫描原卷'}
        ] as const)" :key="item.key" :class="{active:format===item.key}" :aria-pressed="format===item.key" :disabled="item.key==='pdf'&&!pdfAvailable" @click="format=item.key">{{item.title}}<span>{{item.desc}}</span></button></div>
        <p v-if="format==='txt'" class="format-note small muted">纯文本不包含页边距或段落排版。</p>
        <p v-else-if="format==='source_pdf'" class="format-note small muted">原始 PDF 将直接导出真题原卷 PDF，不应用板块筛选或排版设置。</p>
        <label class="mode-field">多套试卷<select v-model="mode"><option value="separate">每套独立文件（多套打包 ZIP）</option><option value="merged">合并为一个文件</option></select></label>
        <div class="field-label format-label" style="margin-top:12px">附带资源（默认不导出）</div>
        <div class="extra-export-options">
          <label class="checkbox-line">
            <input v-model="includeAudio" type="checkbox">
            <span>同步导出听力音频文件</span>
          </label>
          <label class="checkbox-line">
            <input v-model="includeAnswers" type="checkbox">
            <span>同步导出答案与解析（仅导出所选模块的结构化答案数据，不导出答案 PDF）</span>
          </label>
          <div v-if="includeAnswers" class="answer-mode-group" role="group" aria-label="答案导出模式">
            <div class="answer-mode-switch">
              <button type="button" :class="{active:answerMode==='quick'}" :aria-pressed="answerMode==='quick'" @click="answerMode='quick'">
                <strong>速查版</strong>
                <span>5列答案网格 + 范文/译文</span>
              </button>
              <button type="button" :class="{active:answerMode==='detailed'}" :aria-pressed="answerMode==='detailed'" @click="answerMode='detailed'">
                <strong>精讲版</strong>
                <span>含逐题解析、原文依据与词汇</span>
              </button>
            </div>
          </div>
          <p v-if="includeAnswers&&format==='source_pdf'&&!pdfAvailable" class="small muted" style="margin:2px 0 0">
            提示：未检测到 Word/LibreOffice 时，结构化答案无法转为 PDF。
          </p>
        </div>
        <CompletionSettings />
      </div>
      <div v-if="format!=='txt'&&format!=='source_pdf'" v-show="settingsTab==='layout'" id="layout-settings" role="tabpanel" aria-labelledby="layout-settings-tab"><LayoutSettings :layout="layout" @reset="resetLayout" /><p class="small muted layout-note">调整参数后，重新生成排版预览。</p></div>
      <template v-if="format!=='source_pdf'">
        <details v-if="problems.length" class="quality-warning"><summary>所选内容有 {{problems.length}} 条提示</summary><ul><li v-for="problem in problems" :key="problem">{{problem}}</li></ul></details>
        <p v-if="hasMissing" class="quality-message">所选板块有缺失，请返回调整试卷或内容。</p>
        <label v-else-if="problems.length" class="checkbox-line warning-confirm"><input v-model="allowWarnings" type="checkbox">我已了解问题，仍导出待核对内容</label>
      </template>
    </div>
  </aside>
</template>

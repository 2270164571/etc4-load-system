<script setup lang="ts">
import type { Exam } from '../../../../api/types'
import type { PracticeExamSummary } from '../../../../api/practice-types'
import Icon from '../../../../components/Icon.vue'
import PartAvailability from './PartAvailability.vue'
import { usePartAvailability } from '../composables/usePartAvailability'
import { formatTime } from '../../../../utils/format'
const props=defineProps<{items:Exam[];selectedIds:string[];allSelected:boolean;activeId?:string;loading:boolean;practiceSummary?:Record<string,PracticeExamSummary>}>()
defineEmits<{select:[id:string];all:[];preview:[exam:Exam];listen:[exam:Exam];answers:[exam:Exam];practice:[exam:Exam];override:[exam:Exam]}>()
const {rows}=usePartAvailability(()=>props.items)
function practiceLabel(examId:string){
  const item=props.practiceSummary?.[examId]
  if(!item)return '开始答题'
  if(item.in_progress_id)return '继续答题'
  if(item.submitted_count>0)return `再次答题 (${item.submitted_count})`
  return '开始答题'
}
</script>
<template>
  <div class="table-wrap" tabindex="0" aria-label="试卷列表滚动区域">
    <div v-if="loading" class="empty-state"><span class="spinner"></span><h3>正在读取试卷目录</h3></div>
    <div v-else-if="!items.length" class="empty-state"><Icon name="book" /><h3>当前范围没有试卷</h3><p>可前往「版本同步」拉取官方大版本，或清除搜索筛选条件。</p></div>
    <table v-else class="exam-table"><thead><tr><th class="check-cell"><input type="checkbox" aria-label="全选当前筛选结果" :checked="allSelected" @change="$emit('all')"></th><th>试卷 / 考试时间</th><th>可用内容</th><th>状态 / 版本</th><th>修改时间</th><th scope="col" class="exam-resource-cell">查看听力</th><th scope="col" class="exam-resource-cell">查看试卷答案</th><th scope="col" class="exam-resource-cell">在线答题</th><th scope="col" class="exam-resource-cell">本地修订</th></tr></thead>
      <tbody><tr v-for="{exam,availability} in rows" :key="exam.id" :class="{selected:selectedIds.includes(exam.id),viewing:activeId===exam.id}">
        <td class="check-cell"><input type="checkbox" :aria-label="`选择 ${exam.title}`" :checked="selectedIds.includes(exam.id)" @change="$emit('select',exam.id)"></td>
        <td><button class="exam-title" :aria-label="`查看 ${exam.title}`" @click="$emit('preview',exam)">{{exam.year}} 年 {{exam.month}} 月<span>第 {{exam.set_number}} 套</span></button><div class="exam-subtitle">{{exam.level==='cet4'?'CET–4':'CET–6'}}<span v-if="exam.scope==='partial'"> · 部分板块</span><span v-if="exam.official_version || exam.official_revision"> · {{exam.official_version || `v${exam.official_revision}`}}</span><span v-if="exam.sync_status==='conflict'" style="color:#a12c2c;font-weight:600"> · 同步冲突</span><span v-else-if="exam.local_modified" style="color:#235b4b;font-weight:600"> · {{exam.local_source==='community_patch'?'社区补丁':'本地修改'}}</span></div></td>
        <td><PartAvailability :items="availability" /></td>
        <td><span class="quality-pill" :class="exam.status">{{exam.status==='ready'?'结构完整':exam.status==='review'?'需核对':'待提取'}}</span></td>
        <td class="exam-date">{{formatTime(exam.updated_at)}}</td>
        <td class="exam-resource-cell" :title="exam.audio?'打开听力播放器':'尚未挂载听力音频'"><button type="button" class="secondary-button exam-resource-button" :aria-label="`查看 ${exam.title} 的听力${exam.audio?'':'（暂无音频）'}`" :disabled="!exam.audio" @click="$emit('listen',exam)">{{exam.audio?'查看听力':'暂无音频'}}</button></td>
        <td class="exam-resource-cell"><button type="button" class="secondary-button exam-resource-button" :aria-label="`查看 ${exam.title} 的试卷答案`" @click="$emit('answers',exam)">查看试卷答案</button></td>
        <td class="exam-resource-cell"><button type="button" class="secondary-button exam-resource-button" :aria-label="`开始 ${exam.title} 在线答题`" @click="$emit('practice',exam)">{{practiceLabel(exam.id)}}</button></td>
        <td class="exam-resource-cell"><button type="button" class="secondary-button exam-resource-button" :aria-label="`本地修订 ${exam.title}`" @click="$emit('override',exam)">修订</button></td>
      </tr></tbody>
    </table>
  </div>
</template>

<script setup lang="ts">
import type { Exam, Omission } from '../../../../api/types'
import { useWorkbenchContext } from '../composables/useWorkbench'

const {
  completionMode,
  completionRows,
  defaultCandidate,
} = useWorkbenchContext()

function omissionReasonText(exam: Exam, omission: Omission): string {
  const levelName = exam.level === 'cet4' ? '四级' : '六级'
  if (omission.part === 'listening' && omission.state === 'omitted') {
    const q = omission.evidence?.quote || ''
    if (/一套|1\s*套|仅考了?1|共考了?1/.test(q)) {
      return `（本次${levelName}考试只考了一套听力，故本卷省略）`
    }
    return `（本次${levelName}考试只考了两套听力，故本卷省略）`
  }
  return omission.state === 'omitted' ? '（原卷省略）' : '（源文件未提供）'
}
</script>
<template>
  <fieldset v-if="completionRows.length" class="completion-settings">
    <legend>省略内容处理</legend>
    <div class="completion-mode-group" role="radiogroup" aria-label="省略内容处理方式">
      <label class="completion-mode-pill" :class="{ 'is-active': completionMode === 'original' }">
        <input v-model="completionMode" type="radio" value="original" name="completion-mode">
        <span>保持原始范围</span>
      </label>
      <label class="completion-mode-pill" :class="{ 'is-active': completionMode === 'fill' }">
        <input v-model="completionMode" type="radio" value="fill" name="completion-mode">
        <span>补全省略内容</span>
      </label>
    </div>

    <div class="completion-card-list">
      <div v-for="{ exam, omission } in completionRows" :key="omission.id" class="completion-card">
        <div class="completion-card-main">
          <div v-if="defaultCandidate(omission)" class="completion-card-source">
            填充试卷：{{ defaultCandidate(omission)!.source_title }}
          </div>
          <div v-else class="completion-card-source is-empty">暂无可用填充试卷</div>
          <div class="completion-card-meta">
            <span>{{ omission.label }}</span>
            <span class="completion-card-note">{{ omissionReasonText(exam, omission) }}</span>
          </div>
        </div>
      </div>
    </div>
  </fieldset>
</template>

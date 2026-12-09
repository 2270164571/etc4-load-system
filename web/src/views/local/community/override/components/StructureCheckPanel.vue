<script setup lang="ts">
import type { OverrideIssue } from '../types'

const props = defineProps<{ issues: OverrideIssue[]; partName: string; dirty: boolean }>()
const emit = defineEmits<{ locate: [issue: OverrideIssue] }>()
</script>
<template>
  <section aria-label="结构检查结果">
    <div class="override-section-heading">
      <div>
        <h2>结构检查结果</h2>
        <p>{{ partName }} · {{ issues.length }} 项提示</p>
      </div>
    </div>
    <p v-if="dirty" class="override-help" role="status">当前包含未保存的修改；点击顶部「结构检查」或保存后可刷新整卷结构检查结果。</p>
    <div v-if="!issues.length" class="override-proof-empty">
      <strong>该模块结构检查通过</strong>
      <p>板块、题号、选项及 Markdown 格式符合现有检查规则。</p>
    </div>
    <article v-for="issue in props.issues" :key="issue.id" class="override-structure-finding">
      <div class="override-structure-finding-heading">
        <span class="override-status" :class="issue.severity === 'error' ? 'status-red' : 'status-amber'">
          {{ issue.markdown ? '格式提示' : issue.severity === 'error' ? '结构问题' : '结构提示' }}
        </span>
      </div>
      <p>{{ issue.message }}</p>
      <div class="override-structure-finding-actions">
        <button class="secondary-button" @click="emit('locate', issue)">定位到正文</button>
      </div>
    </article>
  </section>
</template>

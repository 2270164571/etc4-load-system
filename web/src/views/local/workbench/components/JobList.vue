<script setup lang="ts">
import type { TaskCategory, UnifiedTask, UnifiedTaskStatus } from '../../../../api/types'
import Icon from '../../../../components/Icon.vue'

defineProps<{
  tasks: UnifiedTask[]
  clearing?: boolean
}>()

const emit = defineEmits<{
  clear: [category: TaskCategory, id: string]
  cancel: [category: TaskCategory, id: string]
  navigate: [route: string]
}>()

const categoryLabels: Record<TaskCategory, string> = {
  export: '导出',
  answer: 'AI 答案',
  el_import: 'EL 导入',
  speaklab_tts: '口语合成',
}

const categoryIcons: Record<TaskCategory, 'file' | 'edit' | 'upload' | 'headphones'> = {
  export: 'file',
  answer: 'edit',
  el_import: 'upload',
  speaklab_tts: 'headphones',
}

const statusLabels: Record<UnifiedTaskStatus, string> = {
  queued: '等待处理',
  running: '进行中',
  ready: '待导入',
  paused: '已暂停',
  completed: '已完成',
  partial: '部分完成',
  failed: '未完成',
  cancelled: '已取消',
}

function isActive(status: UnifiedTaskStatus): boolean {
  return status === 'queued' || status === 'running'
}
</script>
<template>
  <TransitionGroup v-if="tasks.length" name="list-item" tag="section" class="jobs-panel" aria-label="任务列表">
    <div v-for="task in tasks" :key="`${task.category}:${task.id}`" :data-job-id="task.id" class="job-row">
      <div class="job-icon" :class="`cat-${task.category}`">
        <Icon :name="categoryIcons[task.category]" />
      </div>
      <div class="job-info">
        <div class="job-title-line">
          <strong>{{ task.title }}</strong>
          <span class="task-cat-tag">{{ categoryLabels[task.category] }}</span>
          <span class="task-status-pill" :class="`status-${task.status}`">{{ statusLabels[task.status] }}</span>
        </div>
        <p class="job-meta">
          {{ task.subtitle }}
          <template v-if="task.stage"> · {{ task.stage }}</template>
          <template v-if="task.total > 0"> · {{ task.completed }} / {{ task.total }}</template>
        </p>
        <p v-if="task.error" class="job-error">{{ task.error }}</p>
        <p v-for="issue in task.errors" :key="issue" class="job-error">{{ issue }}</p>
        <progress v-if="isActive(task.status)" :value="task.progress_pct" max="100" aria-label="任务进度"></progress>
      </div>
      <div class="job-actions">
        <a v-if="task.download_url" class="download-link" :href="task.download_url">
          <Icon name="download" />下载
        </a>
        <button v-else-if="task.route" class="text-button task-nav-btn" @click="emit('navigate', task.route)">
          查看
        </button>
        <span v-else-if="isActive(task.status) && !task.can_cancel" class="spinner" aria-label="处理中"></span>
        <button
          v-if="task.can_cancel"
          class="text-button task-cancel-btn"
          @click="emit('cancel', task.category, task.id)"
        >
          停止
        </button>
        <button
          v-if="task.can_clear"
          class="text-button"
          :disabled="clearing"
          title="清除列表记录，保留已生成内容"
          @click="emit('clear', task.category, task.id)"
        >
          清除
        </button>
      </div>
    </div>
  </TransitionGroup>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import type { TaskCategory, TaskCenterCounts, UnifiedTask } from '../../../../api/types'
import Icon from '../../../../components/Icon.vue'
import JobList from './JobList.vue'

const props = defineProps<{
  open: boolean
  tasks: UnifiedTask[]
  counts: TaskCenterCounts
  clearing: boolean
}>()

const emit = defineEmits<{
  close: []
  clear: [category?: TaskCategory, id?: string]
  cancel: [category: TaskCategory, id: string]
}>()

const router = useRouter()
const drawer = ref<HTMLDialogElement | null>(null)
const activeTab = ref<'all' | TaskCategory>('all')

const tabs: Array<{ key: 'all' | TaskCategory; label: string }> = [
  { label: '全部', key: 'all' },
  { label: '导出', key: 'export' },
  { label: 'AI 答案', key: 'answer' },
  { label: 'EL 导入', key: 'el_import' },
  { label: '口语合成', key: 'speaklab_tts' },
]

const filteredTasks = computed(() =>
  activeTab.value === 'all'
    ? props.tasks
    : props.tasks.filter(task => task.category === activeTab.value),
)

const hasClearable = computed(() => filteredTasks.value.some(task => task.can_clear))

function tabCount(key: 'all' | TaskCategory): number {
  return key === 'all' ? props.counts.total : (props.counts.by_category[key] ?? 0)
}

function clearCurrent() {
  emit('clear', activeTab.value === 'all' ? undefined : activeTab.value)
}

function navigateToTask(route: string) {
  emit('close')
  void router.push(route)
}

watch(() => props.open, open => {
  if (open) drawer.value?.showModal()
  else drawer.value?.close()
})
onMounted(() => {
  if (props.open) drawer.value?.showModal()
})

function closeOnBackdrop(event: MouseEvent) {
  const element = drawer.value
  if (!element || event.target !== element) return
  const rect = element.getBoundingClientRect()
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) {
    emit('close')
  }
}
</script>
<template>
  <dialog ref="drawer" class="task-drawer" aria-labelledby="tasks-title" @cancel.prevent="emit('close')" @close="emit('close')" @click="closeOnBackdrop">
    <header class="drawer-header">
      <div>
        <h2 id="tasks-title">任务中心</h2>
        <p class="small muted">统一查看导出、AI 答案生成、EL 导入与口语合成进度。</p>
      </div>
      <button class="icon-button" aria-label="关闭任务面板" @click="emit('close')"><Icon name="close" /></button>
    </header>
    <div class="drawer-body">
      <div class="task-filter-bar" role="tablist" aria-label="任务类型筛选">
        <button
          v-for="tab in tabs"
          :key="tab.key"
          role="tab"
          :aria-selected="activeTab === tab.key"
          class="task-filter-tab"
          :class="{ active: activeTab === tab.key }"
          @click="activeTab = tab.key"
        >
          <span>{{ tab.label }}</span>
          <span v-if="tabCount(tab.key) > 0" class="task-filter-count">{{ tabCount(tab.key) }}</span>
        </button>
      </div>
      <div class="jobs-toolbar">
        <span class="small muted">
          <template v-if="counts.active > 0">{{ counts.active }} 个任务进行中</template>
          <template v-else>进行中的任务会实时更新</template>
        </span>
        <button class="secondary-button" :disabled="clearing || !hasClearable" @click="clearCurrent">
          {{ clearing ? '正在清除…' : '清除已结束记录' }}
        </button>
      </div>
      <JobList
        :tasks="filteredTasks"
        :clearing="clearing"
        @clear="(cat, id) => emit('clear', cat, id)"
        @cancel="(cat, id) => emit('cancel', cat, id)"
        @navigate="navigateToTask"
      />
      <div v-if="!filteredTasks.length" class="empty-state">
        <Icon name="tasks" />
        <h3>暂无任务记录</h3>
        <p>发起导出、AI 答案生成、EL 导入或口语合成后，可在此统一查看进度。</p>
      </div>
    </div>
    <footer class="drawer-footer small muted">共 {{ counts.total }} 条任务 · 清除记录不会删除已生成的本地文件与答案</footer>
  </dialog>
</template>

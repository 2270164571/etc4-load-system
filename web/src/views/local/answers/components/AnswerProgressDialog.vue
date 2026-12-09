<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import Icon from '../../../../components/Icon.vue'
import type { AnswerPart, AnswerRun, AnswerRunTask } from '../../../../api/answer-types'

const props = defineProps<{
  open: boolean
  run: AnswerRun | null
  busy?: boolean
}>()

const emit = defineEmits<{
  close: []
  cancel: []
  retry: [unitIds?: string[]]
}>()

const dialog = ref<HTMLDialogElement | null>(null)
const nowTick = ref(Date.now())
let ticker: ReturnType<typeof setInterval> | undefined

const isActive = computed(() => !!props.run && ['queued', 'running'].includes(props.run.status))

const taskList = computed<AnswerRunTask[]>(() => {
  const r = props.run
  if (!r) return []
  if (r.tasks?.length) return r.tasks
  return [
    {
      unit_id: r.unit_id,
      title: r.unit_id,
      part: (r.unit_id.startsWith('reading_c') ? 'reading_c' : r.unit_id) as AnswerPart,
      status: r.status === 'partial' ? 'failed' : r.status,
      stage: r.stage,
      completed: r.completed,
      total: r.total,
      error: r.error,
    },
  ]
})

const isParallel = computed(() => (props.run?.parallel_workers || 0) > 1 || taskList.value.length > 1)
const workerCount = computed(() => props.run?.parallel_workers || (taskList.value.length > 1 ? Math.min(taskList.value.length, 6) : 1))

const completedTaskCount = computed(() => taskList.value.filter(t => t.status === 'completed').length)
const runningTaskCount = computed(() => taskList.value.filter(t => t.status === 'running').length)
const failedTasks = computed(() => taskList.value.filter(t => t.status === 'failed'))

const overallPercent = computed(() => {
  const r = props.run
  if (!r) return 0
  if (r.status === 'completed') return 100
  if (!r.total) return 0
  return Math.min(100, Math.round((r.completed / r.total) * 100))
})

const elapsedText = computed(() => {
  const r = props.run
  if (!r?.created_at) return ''
  const start = Date.parse(r.created_at)
  if (Number.isNaN(start)) return ''
  const end = r.finished_at ? Date.parse(r.finished_at) : nowTick.value
  const secs = Math.max(0, Math.floor(((Number.isNaN(end) ? nowTick.value : end) - start) / 1000))
  const m = Math.floor(secs / 60)
  const s = secs % 60
  return m > 0 ? `${m} 分 ${String(s).padStart(2, '0')} 秒` : `${s} 秒`
})

const headingTitle = computed(() => {
  const r = props.run
  if (!r) return '答案生成进度'
  if (r.status === 'completed') return '答案生成完成'
  if (r.status === 'partial') return '部分题型已完成（失败项可重试）'
  if (r.status === 'failed') return '答案生成未完成'
  if (r.status === 'cancelled') return '已停止生成'
  return isParallel.value ? '正在多线程并行生成答案' : '正在生成答案与解析'
})

function statusMeta(status: AnswerRun['status'] | AnswerRunTask['status']) {
  if (status === 'completed') return { label: '已完成', tone: 'is-green' }
  if (status === 'partial') return { label: '部分完成', tone: 'is-amber' }
  if (status === 'running') return { label: '生成中', tone: 'is-amber' }
  if (status === 'failed') return { label: '失败', tone: 'is-red' }
  if (status === 'cancelled') return { label: '已停止', tone: 'is-muted' }
  return { label: '等待中', tone: 'is-muted' }
}

function taskPercent(task: AnswerRunTask): number {
  if (task.status === 'completed') return 100
  if (!task.total) return 0
  return Math.min(100, Math.round((task.completed / task.total) * 100))
}

function syncDialog() {
  const el = dialog.value
  if (!el) return
  if (props.open && props.run) {
    if (!el.open) el.showModal()
  } else if (el.open) {
    el.close()
  }
}

function backdrop(event: MouseEvent) {
  const el = dialog.value
  if (!el || event.target !== el) return
  const rect = el.getBoundingClientRect()
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) {
    emit('close')
  }
}

function stopTicker() {
  if (ticker) {
    clearInterval(ticker)
    ticker = undefined
  }
}

watch(
  () => [props.open, props.run?.id, isActive.value] as const,
  async () => {
    await nextTick()
    syncDialog()
    stopTicker()
    if (props.open && isActive.value) {
      nowTick.value = Date.now()
      ticker = setInterval(() => {
        nowTick.value = Date.now()
      }, 1000)
    }
  },
  { immediate: true },
)

onUnmounted(stopTicker)
</script>

<template>
  <Teleport to="body">
    <dialog
      ref="dialog"
      id="answer-progress-dialog"
      class="answer-progress-dialog"
      aria-labelledby="answer-progress-title"
      @cancel.prevent="emit('close')"
      @click="backdrop"
    >
      <div v-if="run" class="answer-progress-shell">
        <header class="answer-progress-heading">
          <div>
            <span class="answer-progress-eyebrow">ANSWER GENERATION PROGRESS</span>
            <h2 id="answer-progress-title">{{ headingTitle }}</h2>
          </div>
          <button type="button" class="icon-button" aria-label="关闭进度弹窗" @click="emit('close')">
            <Icon name="close" />
          </button>
        </header>

        <div class="answer-progress-body">
          <section class="answer-progress-summary" aria-label="总体生成进度">
            <div class="answer-progress-summary-top">
              <div class="answer-progress-badges">
                <span class="answer-progress-pill" :class="statusMeta(run.status).tone">
                  <span v-if="isActive" class="spinner" aria-hidden="true"></span>
                  {{ statusMeta(run.status).label }}
                </span>
                <span v-if="isParallel" class="answer-progress-pill is-blue">
                  多线程并行 · {{ workerCount }} 线程
                </span>
                <span class="answer-progress-meta">{{ run.model }}</span>
              </div>
              <span v-if="elapsedText" class="answer-progress-meta">耗时 {{ elapsedText }}</span>
            </div>

            <p class="answer-progress-stage">{{ run.stage }}</p>

            <div class="answer-progress-bar-row">
              <progress
                v-if="run.total"
                :value="run.completed"
                :max="run.total"
                aria-label="总体答案生成进度"
              ></progress>
              <progress v-else aria-label="正在准备生成任务"></progress>
              <span>
                {{ run.total ? `${run.completed} / ${run.total} 步（${overallPercent}%）` : '正在准备…' }}
              </span>
            </div>
          </section>

          <p v-if="run.error" class="answer-progress-error" role="alert">{{ run.error }}</p>

          <div class="answer-progress-list-head">
            <span>各题型任务进度</span>
            <span>
              已完成 {{ completedTaskCount }} / {{ taskList.length }} 项
              <template v-if="runningTaskCount > 0"> · {{ runningTaskCount }} 项并行运行中</template>
            </span>
          </div>

          <div class="answer-progress-list">
            <article
              v-for="task in taskList"
              :key="task.unit_id"
              class="answer-progress-item"
              :class="`is-${task.status}`"
            >
              <div class="answer-progress-item-top">
                <div class="answer-progress-item-title">
                  <span class="answer-progress-pill" :class="statusMeta(task.status).tone">
                    {{ statusMeta(task.status).label }}
                  </span>
                  <strong>{{ task.title }}</strong>
                </div>
                <div class="answer-progress-item-right">
                  <span class="answer-progress-item-steps">
                    {{ task.total ? `${task.completed} / ${task.total} 步（${taskPercent(task)}%）` : '等待分配' }}
                  </span>
                  <button
                    v-if="!isActive && task.status === 'failed'"
                    type="button"
                    class="secondary-button answer-progress-retry-btn"
                    :disabled="busy"
                    @click="emit('retry', [task.unit_id])"
                  >
                    重试此项
                  </button>
                </div>
              </div>
              <p class="answer-progress-item-stage">{{ task.error || task.stage }}</p>
              <progress
                v-if="task.total"
                :value="task.completed"
                :max="task.total"
                :aria-label="`${task.title} 生成进度`"
              ></progress>
            </article>
          </div>
        </div>

        <footer class="answer-progress-footer">
          <p class="answer-progress-hint">
            {{
              isActive
                ? '关闭弹窗后生成任务仍会在后台继续运行，可随时重新打开查看。'
                : run.status === 'completed'
                  ? '全部所选内容已保存至本地答案层。'
                  : run.status === 'partial'
                    ? '已完成项已自动保存至本地答案层，可仅重试失败项。'
                    : '失败项未保存，原有已保存答案保持不变。'
            }}
          </p>
          <div class="answer-progress-footer-btns">
            <template v-if="isActive">
              <button
                type="button"
                class="secondary-button"
                :disabled="run.cancel_requested"
                @click="emit('cancel')"
              >
                {{ run.cancel_requested ? '正在停止…' : '停止生成' }}
              </button>
              <button type="button" class="primary-button" @click="emit('close')">后台运行</button>
            </template>
            <template v-else>
              <button type="button" class="secondary-button" @click="emit('close')">关闭</button>
              <button
                v-if="failedTasks.length"
                type="button"
                class="primary-button"
                :disabled="busy"
                @click="emit('retry', failedTasks.map(t => t.unit_id))"
              >
                重试失败项（{{ failedTasks.length }}）
              </button>
            </template>
          </div>
        </footer>
      </div>
    </dialog>
  </Teleport>
</template>

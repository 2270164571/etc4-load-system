import { ref, computed, watch, onUnmounted } from 'vue'
import type { AnswerDocument, AnswerGenerationSelection, AnswerMaterial, AnswerWorkspace } from '../../../../../api/answer-types'
import { answersApi } from '../../../../../api/modules/answers'
import { showConfirm, showError, showSuccess } from '../../../../../composables/useFeedbackPopup'
import { retrySelectionsForRun } from '../../../answers/composables/useGenerationSelection'
import { parseAnswerMarkdown, serializeAnswerMarkdown } from './answer-markdown'

export function useAnswerOverride(getExamId: () => string | null) {
  const workspace = ref<AnswerWorkspace | null>(null)
  const activeUnitId = ref('')
  const loading = ref(false)
  const saving = ref(false)
  const generating = ref(false)
  const progressOpen = ref(false)
  const trackedRunId = ref<string | null>(null)
  const error = ref('')
  const notice = ref('')
  let pollTimer: ReturnType<typeof setInterval> | undefined
  let polling = false

  watch(error, msg => {
    if (!msg) return
    showError('答案操作失败', msg)
    error.value = ''
  })

  watch(notice, msg => {
    if (!msg) return
    showSuccess('操作完成', msg)
    notice.value = ''
  })

  const savedTexts = ref<Record<string, string>>({})
  const draftTexts = ref<Record<string, string>>({})

  const units = computed<AnswerMaterial[]>(() => workspace.value?.units || [])
  const activeUnit = computed<AnswerMaterial | null>(
    () => units.value.find(u => u.id === activeUnitId.value) || units.value[0] || null,
  )
  const activeDocument = computed<AnswerDocument | null>(() => {
    const u = activeUnit.value
    if (!u || !workspace.value) return null
    return workspace.value.documents[u.id] ?? null
  })

  const activeMarkdown = computed(() => {
    const u = activeUnit.value
    if (!u) return ''
    return draftTexts.value[u.id] ?? savedTexts.value[u.id] ?? ''
  })

  const activeParse = computed(() => {
    const examId = getExamId()
    const u = activeUnit.value
    if (!examId || !u) return { value: null, errors: [] as string[] }
    const parsed = parseAnswerMarkdown(examId, u, activeMarkdown.value, activeDocument.value?.result ?? null)
    return parsed
  })

  const dirtyUnitIds = computed(() =>
    units.value
      .filter(u => (draftTexts.value[u.id] ?? '') !== (savedTexts.value[u.id] ?? ''))
      .map(u => u.id),
  )

  const activeDirty = computed(() => {
    const u = activeUnit.value
    if (!u) return false
    return (draftTexts.value[u.id] ?? '') !== (savedTexts.value[u.id] ?? '')
  })

  const dirty = computed(() => dirtyUnitIds.value.length > 0)
  const activeRun = computed(() => workspace.value?.runs.find(run => ['queued', 'running'].includes(run.status)) || null)
  const trackedRun = computed(() => (trackedRunId.value ? workspace.value?.runs.find(r => r.id === trackedRunId.value) : null) || activeRun.value || null)
  const lastFailedRun = computed(() => {
    const first = workspace.value?.runs[0]
    return first && ['partial', 'failed'].includes(first.status) ? first : null
  })
  const canGenerateSelection = computed(() => units.value.some(u => u.available) && !activeRun.value && !generating.value && !loading.value)

  const unitStatuses = computed(() => {
    const map: Record<string, { short: string; label: string; tone: string }> = {}
    for (const u of units.value) {
      const doc = workspace.value?.documents[u.id] ?? null
      const isDirty = (draftTexts.value[u.id] ?? '') !== (savedTexts.value[u.id] ?? '')
      if (isDirty) {
        map[u.id] = { short: '改', label: '有未保存修订', tone: 'status-amber' }
      } else if (doc?.answer_layer === 'local') {
        map[u.id] = { short: '本', label: doc.stale ? '本地答案（原文已变）' : '本地已修订', tone: doc.stale ? 'status-amber' : 'status-blue' }
      } else if (doc) {
        map[u.id] = { short: '官', label: doc.stale ? '官方答案（原文已变）' : '官方答案', tone: doc.stale ? 'status-amber' : 'status-green' }
      } else {
        map[u.id] = { short: '空', label: '暂无答案', tone: 'status-muted' }
      }
    }
    return map
  })

  function hydrateUnitTexts(ws: AnswerWorkspace, keepDirty = false) {
    const nextSaved: Record<string, string> = {}
    const nextDraft: Record<string, string> = {}
    for (const u of ws.units) {
      const doc = ws.documents[u.id] ?? null
      const text = serializeAnswerMarkdown(u, doc?.result ?? null)
      nextSaved[u.id] = text
      const wasDirty = keepDirty && (draftTexts.value[u.id] ?? '') !== (savedTexts.value[u.id] ?? '')
      nextDraft[u.id] = wasDirty ? draftTexts.value[u.id] : text
    }
    savedTexts.value = nextSaved
    draftTexts.value = nextDraft
    if (!activeUnitId.value || !ws.units.some(u => u.id === activeUnitId.value)) {
      activeUnitId.value = ws.units[0]?.id || ''
    }
  }

  async function load(force = false, keepDirty = false) {
    const examId = getExamId()
    if (!examId) return
    if (workspace.value?.exam.id === examId && !force) return
    loading.value = true
    error.value = ''
    try {
      const ws = await answersApi.workspace(examId)
      workspace.value = ws
      hydrateUnitTexts(ws, keepDirty)
      if (ws.runs.some(run => ['queued', 'running'].includes(run.status))) {
        startPolling()
      }
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      loading.value = false
    }
  }

  function updateMarkdown(text: string) {
    const u = activeUnit.value
    if (!u) return
    draftTexts.value = { ...draftTexts.value, [u.id]: text }
    error.value = ''
  }

  function discardActive() {
    const u = activeUnit.value
    if (!u) return
    draftTexts.value = { ...draftTexts.value, [u.id]: savedTexts.value[u.id] ?? '' }
    error.value = ''
    notice.value = `已放弃「${u.title}」的未保存答案修改`
  }

  async function saveActive(): Promise<boolean> {
    const examId = getExamId()
    const u = activeUnit.value
    if (!examId || !u) return false
    const parsed = parseAnswerMarkdown(examId, u, activeMarkdown.value, activeDocument.value?.result ?? null)
    if (parsed.errors.length) {
      error.value = `无法保存：${parsed.errors[0]}`
      return false
    }
    saving.value = true
    error.value = ''
    notice.value = ''
    try {
      const savedDoc = await answersApi.saveDocument(examId, u.id, parsed.value as unknown as Record<string, unknown>)
      if (workspace.value) {
        workspace.value = {
          ...workspace.value,
          documents: { ...workspace.value.documents, [u.id]: savedDoc },
        }
      }
      const normalized = serializeAnswerMarkdown(u, savedDoc.result)
      savedTexts.value = { ...savedTexts.value, [u.id]: normalized }
      draftTexts.value = { ...draftTexts.value, [u.id]: normalized }
      notice.value = `已保存「${u.title}」本地答案修订（仅写入 local/answers，不影响官方基线）`
      window.dispatchEvent(new Event('exam-catalogue-changed'))
      return true
    } catch (e) {
      error.value = (e as Error).message
      return false
    } finally {
      saving.value = false
    }
  }

  async function revertActive(): Promise<boolean> {
    const examId = getExamId()
    const u = activeUnit.value
    if (!examId || !u) return false
    if (
      !(await showConfirm({
        title: '还原为官方基线',
        message: `确认将「${u.title}」的本地答案还原为官方基线？`,
        tone: 'warn',
        confirmText: '确认还原',
        confirmVariant: 'danger',
      }))
    ) {
      return false
    }
    saving.value = true
    error.value = ''
    notice.value = ''
    try {
      const res = await answersApi.revertDocument(examId, u.id)
      if (workspace.value) {
        workspace.value = {
          ...workspace.value,
          documents: { ...workspace.value.documents, [u.id]: res.document },
        }
      }
      const nextText = serializeAnswerMarkdown(u, res.document?.result ?? null)
      savedTexts.value = { ...savedTexts.value, [u.id]: nextText }
      draftTexts.value = { ...draftTexts.value, [u.id]: nextText }
      notice.value = res.document
        ? `已将「${u.title}」还原为官方随包答案`
        : `已清除「${u.title}」的本地答案（当前无官方随包答案）`
      window.dispatchEvent(new Event('exam-catalogue-changed'))
      return true
    } catch (e) {
      error.value = (e as Error).message
      return false
    } finally {
      saving.value = false
    }
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer)
      pollTimer = undefined
    }
  }

  async function pollRun() {
    const run = activeRun.value
    if (!run || polling) return
    polling = true
    try {
      const updated = await answersApi.run(run.exam_id, run.id)
      if (!workspace.value || workspace.value.exam.id !== run.exam_id) return
      workspace.value = {
        ...workspace.value,
        runs: workspace.value.runs.map(r => (r.id === updated.id ? updated : r)),
      }
      if (!['queued', 'running'].includes(updated.status)) {
        stopPolling()
        await load(true, true)
        notice.value = updated.status === 'completed'
          ? '答案已生成并保存。'
          : updated.status === 'partial'
            ? '部分题型已生成并保存，失败项可在进度弹窗中重试。'
            : updated.status === 'cancelled'
              ? '已停止生成。'
              : ''
        if (updated.error) error.value = updated.error
      }
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      polling = false
    }
  }

  function startPolling() {
    if (!pollTimer) {
      pollTimer = setInterval(() => {
        void pollRun()
      }, 1000)
    }
  }

  function openProgress(runId?: string) {
    const targetId = runId || activeRun.value?.id || trackedRun.value?.id || null
    if (!targetId) return
    trackedRunId.value = targetId
    progressOpen.value = true
  }

  function closeProgress() {
    progressOpen.value = false
  }

  async function generateBatch(selections: AnswerGenerationSelection[]) {
    const examId = getExamId()
    if (!examId || !canGenerateSelection.value || !selections.length) return
    generating.value = true
    error.value = ''
    notice.value = ''
    try {
      const run = await answersApi.batch(examId, selections)
      if (workspace.value && workspace.value.exam.id === examId) {
        workspace.value = {
          ...workspace.value,
          runs: [run, ...workspace.value.runs],
        }
        trackedRunId.value = run.id
        progressOpen.value = true
        notice.value = '所选内容已加入生成任务。'
        startPolling()
      }
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      generating.value = false
    }
  }

  async function retryRun(unitIds?: string[]) {
    const run = trackedRun.value || lastFailedRun.value
    const examId = getExamId()
    if (!examId || !run || !canGenerateSelection.value) return
    if (run.scope !== 'batch' && run.scope !== 'choices' && !unitIds?.length) {
      generating.value = true
      error.value = ''
      notice.value = ''
      try {
        const next = await answersApi.generate(run.exam_id, run.unit_id, run.scope, run.question_id || undefined, run.module || undefined)
        if (workspace.value && workspace.value.exam.id === examId) {
          workspace.value = { ...workspace.value, runs: [next, ...workspace.value.runs] }
          trackedRunId.value = next.id
          progressOpen.value = true
          notice.value = '已重新发起生成任务。'
          startPolling()
        }
      } catch (e) {
        error.value = (e as Error).message
      } finally {
        generating.value = false
      }
      return
    }
    const selections = retrySelectionsForRun(run, unitIds)
    if (selections.length) await generateBatch(selections)
  }

  async function cancelRun() {
    const run = activeRun.value
    if (!run) return
    try {
      const updated = await answersApi.cancel(run.exam_id, run.id)
      if (workspace.value && workspace.value.exam.id === run.exam_id) {
        workspace.value = {
          ...workspace.value,
          runs: workspace.value.runs.map(r => (r.id === run.id ? updated : r)),
        }
      }
    } catch (e) {
      error.value = (e as Error).message
    }
  }

  watch(getExamId, nextId => {
    stopPolling()
    workspace.value = null
    activeUnitId.value = ''
    savedTexts.value = {}
    draftTexts.value = {}
    progressOpen.value = false
    trackedRunId.value = null
    error.value = ''
    notice.value = ''
    if (nextId) void load(true)
  })

  onUnmounted(stopPolling)

  return {
    workspace,
    units,
    activeUnitId,
    activeUnit,
    activeDocument,
    activeMarkdown,
    activeParse,
    activeDirty,
    dirty,
    dirtyUnitIds,
    unitStatuses,
    loading,
    saving,
    generating,
    activeRun,
    trackedRun,
    lastFailedRun,
    progressOpen,
    canGenerateSelection,
    error,
    notice,
    load,
    updateMarkdown,
    discardActive,
    saveActive,
    revertActive,
    generateBatch,
    retryRun,
    openProgress,
    closeProgress,
    cancelRun,
  }
}

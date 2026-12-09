import { computed, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { Part } from '../../../../api/types'
import type {
  PracticeAttempt,
  PracticeMode,
  PracticeWorkspace,
  SubjectivePart,
} from '../../../../api/practice-types'
import { practiceApi } from '../../../../api/modules/practice'
import { removePracticeBilingualDraft } from '../../../../utils/storage'
import { showError, showSuccess } from '../../../../composables/useFeedbackPopup'

export const PART_LABELS: Record<Part, string> = {
  writing: '作文',
  listening: '听力',
  reading_a: '选词填空',
  reading_b: '段落匹配',
  reading_c: '仔细阅读',
  translation: '翻译',
}

export const ALL_PARTS: Part[] = ['writing', 'listening', 'reading_a', 'reading_b', 'reading_c', 'translation']

export function formatDuration(totalSeconds: number): string {
  const sec = Math.max(0, Math.floor(totalSeconds || 0))
  const h = Math.floor(sec / 3600)
  const m = Math.floor((sec % 3600) / 60)
  const s = sec % 60
  if (h > 0) return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

export function formatDateTime(value?: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

export function countEnglishWords(text: string): number {
  const matches = (text || '').match(/[A-Za-z]+(?:[-’'][A-Za-z]+)*/g)
  return matches ? matches.length : 0
}

export function usePracticePage() {
  const route = useRoute()
  const router = useRouter()
  const examId = computed(() => String(route.params.examId || ''))

  const workspace = ref<PracticeWorkspace | null>(null)
  const loading = ref(false)
  const busy = ref(false)
  const saving = ref(false)
  const aiBusyPart = ref<SubjectivePart | null>(null)
  const error = ref('')
  const notice = ref('')

  const activeAttempt = ref<PracticeAttempt | null>(null)
  const viewMode = ref<'setup' | 'answering' | 'review'>('setup')
  const activePart = ref<Part>('writing')
  const paused = ref(false)
  const dirty = ref(false)
  const showAnswerSheet = ref(true)
  const checkMode = ref(false)
  const reviewFilter = ref<'all' | 'wrong' | 'no_key'>('all')
  const activeReadingPassageIdx = ref(0)

  let timerHandle: number | null = null
  let autoSaveHandle: number | null = null

  function stopTimers() {
    if (timerHandle !== null) {
      window.clearInterval(timerHandle)
      timerHandle = null
    }
    if (autoSaveHandle !== null) {
      window.clearInterval(autoSaveHandle)
      autoSaveHandle = null
    }
  }

  function startTimers() {
    stopTimers()
    timerHandle = window.setInterval(() => {
      if (!activeAttempt.value || activeAttempt.value.status !== 'in_progress' || paused.value) return
      activeAttempt.value.elapsed_seconds += 1
      const part = activePart.value
      activeAttempt.value.part_durations[part] = (activeAttempt.value.part_durations[part] || 0) + 1
      dirty.value = true
    }, 1000)
    autoSaveHandle = window.setInterval(() => {
      if (dirty.value && activeAttempt.value?.status === 'in_progress') {
        void saveProgress(true)
      }
    }, 12000)
  }

  async function load() {
    if (!examId.value) return
    loading.value = true
    error.value = ''
    try {
      const ws = await practiceApi.workspace(examId.value)
      workspace.value = ws
      if (activeAttempt.value) {
        const refreshed = ws.attempts.find(a => a.id === activeAttempt.value?.id)
        if (refreshed) {
          activeAttempt.value = refreshed
        }
      }
    } catch (err) {
      error.value = (err as Error).message
    } finally {
      loading.value = false
    }
  }

  function syncAttemptIntoWorkspace(updated: PracticeAttempt) {
    activeAttempt.value = updated
    if (!workspace.value) return
    const idx = workspace.value.attempts.findIndex(a => a.id === updated.id)
    if (idx >= 0) {
      workspace.value.attempts[idx] = updated
    } else {
      workspace.value.attempts.unshift(updated)
    }
  }

  async function startNewAttempt(mode: PracticeMode, selectedParts: Part[], timeLimitSeconds: number | null) {
    if (!examId.value) return
    busy.value = true
    error.value = ''
    try {
      const created = await practiceApi.createAttempt(examId.value, {
        mode,
        selected_parts: selectedParts,
        time_limit_seconds: timeLimitSeconds,
      })
      syncAttemptIntoWorkspace(created)
      activePart.value = created.selected_parts[0] || 'writing'
      activeReadingPassageIdx.value = 0
      paused.value = false
      dirty.value = false
      checkMode.value = !!created.answer_revealed
      viewMode.value = 'answering'
      startTimers()
    } catch (err) {
      showError('无法开始答题', (err as Error).message)
    } finally {
      busy.value = false
    }
  }

  function openAttempt(attempt: PracticeAttempt) {
    activeAttempt.value = JSON.parse(JSON.stringify(attempt)) as PracticeAttempt
    activePart.value = activeAttempt.value.last_active_part || activeAttempt.value.selected_parts[0] || 'writing'
    activeReadingPassageIdx.value = 0
    paused.value = false
    dirty.value = false
    checkMode.value = !!activeAttempt.value.answer_revealed
    if (activeAttempt.value.status === 'submitted') {
      stopTimers()
      viewMode.value = 'review'
    } else {
      viewMode.value = 'answering'
      startTimers()
    }
  }

  function switchPart(part: Part) {
    activePart.value = part
    activeReadingPassageIdx.value = 0
    if (activeAttempt.value && activeAttempt.value.status === 'in_progress') {
      activeAttempt.value.last_active_part = part
      activeAttempt.value.timeline_events.push({
        at: new Date().toISOString(),
        event: 'switch_part',
        part,
        detail: `切换至「${PART_LABELS[part]}」`,
      })
      dirty.value = true
    }
  }

  function togglePause() {
    if (!activeAttempt.value || activeAttempt.value.status !== 'in_progress') return
    paused.value = !paused.value
    activeAttempt.value.timeline_events.push({
      at: new Date().toISOString(),
      event: paused.value ? 'paused' : 'resumed',
      part: activePart.value,
      detail: paused.value ? '暂停计时' : '恢复计时',
    })
    dirty.value = true
  }

  async function saveProgress(silent = false) {
    if (!activeAttempt.value || activeAttempt.value.status !== 'in_progress' || saving.value) return
    saving.value = true
    try {
      const att = activeAttempt.value
      const updated = await practiceApi.saveProgress(examId.value, att.id, {
        objective_answers: att.objective_answers,
        flagged_questions: att.flagged_questions,
        eliminated_options: att.eliminated_options,
        subjective_answers: att.subjective_answers,
        elapsed_seconds: att.elapsed_seconds,
        part_durations: att.part_durations,
        last_active_part: activePart.value,
        timeline_events: att.timeline_events,
        answer_revealed: att.answer_revealed,
        revealed_parts: att.revealed_parts || [],
      })
      // Keep current local timer ticks intact if user kept typing during request
      updated.elapsed_seconds = Math.max(updated.elapsed_seconds, att.elapsed_seconds)
      syncAttemptIntoWorkspace(updated)
      dirty.value = false
      if (!silent) {
        notice.value = `已暂存至本地（${new Date().toLocaleTimeString('zh-CN', { hour12: false })}）`
        showSuccess('进度已暂存', '当前作答内容与用时已保存到本机。')
        openSetupView()
      }
    } catch (err) {
      if (!silent) showError('暂存失败', (err as Error).message)
    } finally {
      saving.value = false
    }
  }

  async function submitAttempt() {
    if (!activeAttempt.value || activeAttempt.value.status !== 'in_progress') return
    busy.value = true
    try {
      const att = activeAttempt.value
      const submitted = await practiceApi.submitAttempt(examId.value, att.id, {
        objective_answers: att.objective_answers,
        flagged_questions: att.flagged_questions,
        eliminated_options: att.eliminated_options,
        subjective_answers: att.subjective_answers,
        elapsed_seconds: att.elapsed_seconds,
        part_durations: att.part_durations,
        last_active_part: activePart.value,
        timeline_events: att.timeline_events,
        answer_revealed: att.answer_revealed,
        revealed_parts: att.revealed_parts || [],
      })
      stopTimers()
      dirty.value = false
      syncAttemptIntoWorkspace(submitted)
      viewMode.value = 'review'
      showSuccess('交卷成功', '作答记录、用时轨迹及客观题批改结果已保存到本地。')
    } catch (err) {
      showError('交卷失败', (err as Error).message)
    } finally {
      busy.value = false
    }
  }

  async function saveSelfEval(part: SubjectivePart, score: number | null, criteriaChecks: Record<string, boolean>, notes: string) {
    if (!activeAttempt.value) return
    busy.value = true
    try {
      const updated = await practiceApi.saveSelfEval(examId.value, activeAttempt.value.id, {
        part,
        score,
        criteria_checks: criteriaChecks,
        notes,
      })
      syncAttemptIntoWorkspace(updated)
      showSuccess('自评已保存', `${PART_LABELS[part]}自评已写入本次作答记录。`)
    } catch (err) {
      showError('保存自评失败', (err as Error).message)
    } finally {
      busy.value = false
    }
  }

  async function runAiEval(part: SubjectivePart) {
    if (!activeAttempt.value) return
    aiBusyPart.value = part
    try {
      const updated = await practiceApi.aiEval(examId.value, activeAttempt.value.id, part)
      syncAttemptIntoWorkspace(updated)
      showSuccess('AI 批改完成', `${PART_LABELS[part]}已生成评分与逐句建议。`)
    } catch (err) {
      showError('AI 批改失败', (err as Error).message)
    } finally {
      aiBusyPart.value = null
    }
  }

  async function deleteAttempt(attemptId: string) {
    busy.value = true
    try {
      await practiceApi.deleteAttempt(examId.value, attemptId)
      removePracticeBilingualDraft(attemptId)
      if (workspace.value) {
        workspace.value.attempts = workspace.value.attempts.filter(a => a.id !== attemptId)
      }
      if (activeAttempt.value?.id === attemptId) {
        stopTimers()
        activeAttempt.value = null
        viewMode.value = 'setup'
      }
    } catch (err) {
      showError('删除记录失败', (err as Error).message)
    } finally {
      busy.value = false
    }
  }

  function isPartLocked(part: Part): boolean {
    if (!activeAttempt.value || activeAttempt.value.status !== 'in_progress') return true
    if (activeAttempt.value.revealed_parts?.includes(part)) return true
    if (activeAttempt.value.answer_revealed && !(activeAttempt.value.revealed_parts?.length)) return true
    return false
  }

  function partHasStandardAnswers(part: Part): boolean {
    if (!workspace.value) return false
    if (part === 'writing') return !!workspace.value.standard_answers.writing?.sample_essay
    if (part === 'translation') return !!(workspace.value.standard_answers.translation?.reference_translation?.length)
    const obj = workspace.value.standard_answers.objective
    return Object.values(obj).some(item => item.part === part && !!item.answer)
  }

  function setObjectiveAnswer(questionNumber: number, label: string) {
    if (!activeAttempt.value || isPartLocked(activePart.value)) return
    const key = String(questionNumber)
    if (activeAttempt.value.objective_answers[key] === label) {
      delete activeAttempt.value.objective_answers[key]
    } else {
      activeAttempt.value.objective_answers[key] = label
    }
    dirty.value = true
  }

  function toggleFlag(questionNumber: number) {
    if (!activeAttempt.value || activeAttempt.value.status !== 'in_progress') return
    const key = String(questionNumber)
    const list = activeAttempt.value.flagged_questions
    const idx = list.indexOf(key)
    if (idx >= 0) list.splice(idx, 1)
    else list.push(key)
    dirty.value = true
  }

  function toggleEliminate(questionNumber: number, label: string) {
    if (!activeAttempt.value || isPartLocked(activePart.value)) return
    const key = String(questionNumber)
    const current = activeAttempt.value.eliminated_options[key] || []
    const idx = current.indexOf(label)
    if (idx >= 0) current.splice(idx, 1)
    else current.push(label)
    activeAttempt.value.eliminated_options[key] = current
    dirty.value = true
  }

  function setSubjectiveText(part: SubjectivePart, text: string) {
    if (!activeAttempt.value || isPartLocked(part)) return
    activeAttempt.value.subjective_answers[part] = {
      text,
      word_count: countEnglishWords(text),
    }
    dirty.value = true
  }

  async function revealCurrentPartAnswers() {
    if (!activeAttempt.value || activeAttempt.value.status !== 'in_progress') return
    const part = activePart.value
    if (!partHasStandardAnswers(part)) {
      showError('暂无标准答案', `当前「${PART_LABELS[part]}」尚未录入或生成标准答案，无法提前校对；你可以继续作答，或先前往「查看试卷答案」生成解析。`)
      return
    }
    const revealed = activeAttempt.value.revealed_parts || (activeAttempt.value.revealed_parts = [])
    if (!revealed.includes(part)) {
      revealed.push(part)
    }
    checkMode.value = true
    activeAttempt.value.timeline_events.push({
      at: new Date().toISOString(),
      event: 'reveal_answers',
      part,
      detail: `提前校对「${PART_LABELS[part]}」答案，该板块作答已锁定`,
    })
    dirty.value = true
    await saveProgress(true)
  }

  function backToLibrary() {
    if (dirty.value && activeAttempt.value?.status === 'in_progress') {
      void saveProgress(true)
    }
    stopTimers()
    void router.push('/')
  }

  function openSetupView() {
    if (dirty.value && activeAttempt.value?.status === 'in_progress') {
      void saveProgress(true)
    }
    stopTimers()
    viewMode.value = 'setup'
  }

  const remainingSeconds = computed(() => {
    if (!activeAttempt.value?.time_limit_seconds) return null
    return Math.max(0, activeAttempt.value.time_limit_seconds - activeAttempt.value.elapsed_seconds)
  })

  watch(examId, () => {
    stopTimers()
    activeAttempt.value = null
    viewMode.value = 'setup'
    void load()
  })

  onMounted(() => {
    void load()
  })

  onDeactivated(() => {
    if (dirty.value && activeAttempt.value?.status === 'in_progress') {
      void saveProgress(true)
    }
    stopTimers()
  })

  onBeforeUnmount(() => {
    if (dirty.value && activeAttempt.value?.status === 'in_progress') {
      void saveProgress(true)
    }
    stopTimers()
  })

  return {
    workspace,
    loading,
    busy,
    saving,
    aiBusyPart,
    error,
    notice,
    activeAttempt,
    viewMode,
    activePart,
    paused,
    dirty,
    showAnswerSheet,
    checkMode,
    reviewFilter,
    activeReadingPassageIdx,
    remainingSeconds,
    load,
    startNewAttempt,
    openAttempt,
    switchPart,
    togglePause,
    saveProgress,
    submitAttempt,
    saveSelfEval,
    runAiEval,
    deleteAttempt,
    isPartLocked,
    partHasStandardAnswers,
    setObjectiveAnswer,
    toggleFlag,
    toggleEliminate,
    setSubjectiveText,
    revealCurrentPartAnswers,
    backToLibrary,
    openSetupView,
  }
}

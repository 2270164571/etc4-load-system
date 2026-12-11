<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted } from 'vue'
import type { AnswerResult } from '../../../api/answer-types'
import type {
  ConflictDetail,
  ConflictSummary,
  PatchContentSlide,
  SyncCheckExamDiff,
  SyncCheckResult,
  SyncProgress,
  SyncPullResult,
  SyncStatus,
} from '../../../api/community-types'
import type { Part } from '../../../api/types'
import { communityApi } from '../../../api/modules/community'
import { showError, showSuccess, showWarn } from '../../../composables/useFeedbackPopup'
import Icon from '../../../components/Icon.vue'
import ChangeDiffCardGrid, { type ChangeCardAction, type ChangeCardItem, type ChangeDiffEntry } from './components/ChangeDiffCardGrid.vue'
import { formatTime } from '../../../utils/format'
import './styles/community.css'
import './override/styles/override-modules.css'

const status = ref<SyncStatus | null>(null)
const checkResult = ref<SyncCheckResult | null>(null)
const pullResult = ref<SyncPullResult | null>(null)
const conflicts = ref<ConflictSummary[]>([])
const conflictDetailCache = ref<Record<string, ConflictDetail>>({})
const conflictChoices = ref<Record<string, Record<string, 'official' | 'local'>>>({})
const expandedDiffKeys = ref<Record<string, boolean>>({})
const expandedLocalKey = ref<string | null>(null)
const expandedUpstreamKey = ref<string | null>(null)
const expandedConflictKey = ref<string | null>(null)
const loadingUpstreamKey = ref<string | null>(null)
const loadingConflictKey = ref<string | null>(null)
const upstreamExamDiffCache = ref<Record<string, SyncCheckExamDiff>>({})
const checking = ref(false)
const pulling = ref(false)
const actionBusy = ref(false)
const pullDialogOpen = ref(false)
const pullMediaSelection = ref<Record<'exam_pdf' | 'answer_pdf' | 'audio', boolean>>({
  exam_pdf: false,
  answer_pdf: false,
  audio: false,
})
const syncProgress = ref<SyncProgress | null>(null)
let progressTimer: ReturnType<typeof setInterval> | null = null
const busy = computed(() => checking.value || pulling.value || actionBusy.value)
const isDiffFocused = computed(() => Boolean(expandedLocalKey.value || expandedUpstreamKey.value || expandedConflictKey.value))

function normalizeAction(raw: string | undefined): ChangeCardAction {
  if (raw === 'added' || raw === 'removed') return raw
  return 'modified'
}

function actionLabel(action: ChangeCardAction): '新增' | '修改' | '删除' {
  if (action === 'added') return '新增'
  if (action === 'removed') return '删除'
  return '修改'
}

function mediaCategoryLabel(mediaType: string): string {
  if (mediaType === 'exam_pdf') return '试卷 PDF'
  if (mediaType === 'answer_pdf') return '答案 PDF'
  if (mediaType === 'audio') return '音频'
  return mediaType
}

const INTERNAL_CHANGELOG_NOISE = new Set(['批量标记就绪', '标记就绪', '取消标记就绪', '批量取消就绪'])

function formatPublicChangelog(raw: string | undefined): string {
  const text = (raw || '').trim()
  if (!text || INTERNAL_CHANGELOG_NOISE.has(text)) return ''
  return text
}

function buildAnswerSlide(
  unitId: string,
  label: string,
  changeCount: number,
  before: unknown,
  after: unknown,
): PatchContentSlide | undefined {
  if (before === undefined || after === undefined) return undefined
  const partName = (unitId.split('-')[0] || 'reading_c') as Part
  return {
    id: unitId,
    part: partName,
    label,
    slide_kind: 'answer_unit',
    change_count: changeCount,
    before,
    answer_result: after as AnswerResult,
  }
}

const localChangeCards = computed<ChangeCardItem[]>(() => {
  const list = status.value?.local_changes || []
  const cards: ChangeCardItem[] = []
  for (const lc of list) {
    for (const pd of lc.part_diffs || []) {
      const action = normalizeAction(pd.change_type)
      cards.push({
        key: `lc-part-${lc.exam_id}-${pd.part}`,
        examId: lc.exam_id,
        examTitle: lc.title,
        action,
        actionLabel: actionLabel(action),
        categoryLabel: '试卷数据',
        moduleLabel: pd.label,
        canExpand: action === 'modified' && pd.before !== undefined && pd.after !== undefined,
        before: pd.before,
        after: pd.after,
        partName: pd.part as Part,
        diffsLoaded: true,
      })
    }
    for (const ad of lc.answer_diffs || []) {
      const action = normalizeAction(ad.change_type)
      const slide = action === 'modified' ? buildAnswerSlide(ad.unit_id, ad.label, ad.change_count, ad.before, ad.after) : undefined
      cards.push({
        key: `lc-ans-${lc.exam_id}-${ad.unit_id}`,
        examId: lc.exam_id,
        examTitle: lc.title,
        action,
        actionLabel: actionLabel(action),
        categoryLabel: '答案数据',
        moduleLabel: ad.label.replace(/答案$/, ''),
        canExpand: Boolean(slide),
        before: ad.before,
        after: ad.after,
        slide,
        diffsLoaded: true,
      })
    }
    for (const md of lc.media_diffs || []) {
      const action = normalizeAction(md.change_type)
      cards.push({
        key: `lc-media-${lc.exam_id}-${md.media_type}`,
        examId: lc.exam_id,
        examTitle: lc.title,
        action,
        actionLabel: actionLabel(action),
        categoryLabel: mediaCategoryLabel(md.media_type),
        moduleLabel: '',
        canExpand: false,
        diffsLoaded: true,
      })
    }
  }
  return cards
})

function buildDiffEntriesFromExamDiff(diff: SyncCheckExamDiff): ChangeDiffEntry[] {
  const entries: ChangeDiffEntry[] = []
  for (const pd of diff.part_diffs || []) {
    if (pd.before === undefined && pd.after === undefined) continue
    entries.push({
      id: `part-${pd.part}`,
      label: pd.label,
      kind: 'part',
      partName: pd.part as Part,
      before: pd.before,
      after: pd.after,
    })
  }
  for (const ad of diff.answer_diffs || []) {
    const slide = buildAnswerSlide(ad.unit_id, ad.label, ad.change_count, ad.before, ad.after)
    if (!slide) continue
    entries.push({
      id: `ans-${ad.unit_id}`,
      label: ad.label,
      kind: 'answer',
      before: ad.before,
      after: ad.after,
      slide,
    })
  }
  return entries
}

const upstreamChangeCards = computed<ChangeCardItem[]>(() => {
  const chk = checkResult.value
  if (!chk) return []
  const cards: ChangeCardItem[] = []

  for (const item of chk.added || []) {
    cards.push({
      key: `up-add-${item.exam_id}`,
      examId: item.exam_id,
      examTitle: item.title,
      subtitle: item.version || `v${item.revision}`,
      action: 'added',
      actionLabel: '新增',
      badgeClass: 'green',
      categoryLabel: '试卷数据',
      moduleLabel: '',
      canExpand: false,
      diffsLoaded: true,
    })
  }

  for (const item of chk.modified || []) {
    const cached = upstreamExamDiffCache.value[item.exam_id]
    const subtitle = `${item.local_version || `v${item.local_revision}`} → ${item.upstream_version || `v${item.upstream_revision}`}`
    const modActionLabel = '修改'
    const modBadgeClass: 'amber' = 'amber'
    const hasBodyChange = item.has_body_change !== false && (item.has_body_change || Boolean(item.changed_parts?.length) || Boolean(item.changed_answer_units?.length) || Boolean(item.part_diffs?.length) || Boolean(item.answer_diffs?.length))
    const partsList = item.changed_parts || []
    const partLabels = item.changed_part_labels || []
    const ansUnits = item.changed_answer_units || []
    const ansLabels = item.changed_answer_labels || []
    const isLoaded = Boolean(cached || item.diffs_loaded)

    if (partsList.length || ansUnits.length) {
      partsList.forEach((part, idx) => {
        const pd = (cached?.part_diffs || item.part_diffs || []).find(d => d.part === part)
        cards.push({
          key: `up-part-${item.exam_id}-${part}`,
          examId: item.exam_id,
          examTitle: item.title,
          subtitle,
          action: 'modified',
          actionLabel: modActionLabel,
          badgeClass: modBadgeClass,
          categoryLabel: '试卷数据',
          moduleLabel: pd?.label || partLabels[idx] || part,
          canExpand: true,
          partName: part as Part,
          before: pd?.before,
          after: pd?.after,
          diffsLoaded: isLoaded,
        })
      })
      ansUnits.forEach((unitId, idx) => {
        const ad = (cached?.answer_diffs || item.answer_diffs || []).find(d => d.unit_id === unitId)
        const label = ad?.label || ansLabels[idx] || unitId
        const slide = ad ? buildAnswerSlide(ad.unit_id, ad.label, ad.change_count, ad.before, ad.after) : undefined
        cards.push({
          key: `up-ans-${item.exam_id}-${unitId}`,
          examId: item.exam_id,
          examTitle: item.title,
          subtitle,
          action: 'modified',
          actionLabel: modActionLabel,
          badgeClass: modBadgeClass,
          categoryLabel: '答案数据',
          moduleLabel: label.replace(/答案$/, ''),
          canExpand: true,
          before: ad?.before,
          after: ad?.after,
          slide,
          diffsLoaded: isLoaded,
        })
      })
    } else if (hasBodyChange) {
      const diffEntries = cached ? buildDiffEntriesFromExamDiff(cached) : undefined
      cards.push({
        key: `up-exam-${item.exam_id}`,
        examId: item.exam_id,
        examTitle: item.title,
        subtitle,
        action: 'modified',
        actionLabel: modActionLabel,
        badgeClass: modBadgeClass,
        categoryLabel: '试卷数据',
        moduleLabel: '',
        canExpand: true,
        diffEntries,
        diffsLoaded: isLoaded,
      })
    }

    for (const md of item.media_diffs || []) {
      const action = normalizeAction(md.change_type)
      const mtype = md.media_type === 'exam_pdf' || md.media_type === 'answer_pdf' || md.media_type === 'audio' ? md.media_type : undefined
      cards.push({
        key: `up-media-${item.exam_id}-${md.media_type}`,
        examId: item.exam_id,
        examTitle: item.title,
        subtitle,
        action,
        actionLabel: actionLabel(action),
        categoryLabel: mediaCategoryLabel(md.media_type),
        moduleLabel: '',
        canExpand: false,
        mediaDiffs: [md],
        mediaType: mtype,
        diffsLoaded: true,
      })
    }
  }

  for (const item of chk.deleted || []) {
    cards.push({
      key: `up-del-${item.exam_id}`,
      examId: item.exam_id,
      examTitle: item.title,
      subtitle: item.local_version || `v${item.local_revision}`,
      action: 'removed',
      actionLabel: '下架',
      badgeClass: 'red',
      categoryLabel: '试卷数据',
      moduleLabel: '',
      canExpand: false,
      diffsLoaded: true,
    })
  }

  return cards
})

function toggleLocalCard(card: ChangeCardItem) {
  expandedUpstreamKey.value = null
  expandedConflictKey.value = null
  expandedLocalKey.value = expandedLocalKey.value === card.key ? null : card.key
}

async function toggleUpstreamCard(card: ChangeCardItem) {
  expandedLocalKey.value = null
  expandedConflictKey.value = null
  if (expandedUpstreamKey.value === card.key) {
    expandedUpstreamKey.value = null
    return
  }
  if (!card.diffsLoaded && !upstreamExamDiffCache.value[card.examId]) {
    if (loadingUpstreamKey.value) return
    loadingUpstreamKey.value = card.key
    try {
      const diff = await communityApi.syncCheckExamDiff(card.examId)
      upstreamExamDiffCache.value = {
        ...upstreamExamDiffCache.value,
        [card.examId]: diff,
      }
    } catch (e) {
      showError('加载修改详情失败', (e as Error).message)
      return
    } finally {
      loadingUpstreamKey.value = null
    }
  }
  expandedUpstreamKey.value = card.key
}

const conflictChangeCards = computed<ChangeCardItem[]>(() => {
  return conflicts.value.map(c => {
    const detail = conflictDetailCache.value[c.exam_id]
    const subtitle = `${c.base_version || `v${c.base_revision}`} vs ${c.official_version || `v${c.official_revision}`}`
    const partLabels = c.conflict_part_labels || []
    const ansLabels = c.conflict_answer_labels || []
    const categoryLabel = partLabels.length && ansLabels.length ? '正文 + 答案' : ansLabels.length ? '答案数据' : '试卷数据'
    const moduleLabel = [...partLabels, ...ansLabels.map(l => l.replace(/答案$/, ''))].join('、') || '版本冲突'
    const diffEntries: ChangeDiffEntry[] = []
    if (detail) {
      const totalEntries = (detail.comparisons?.length || 0) + (detail.answer_comparisons?.length || 0)
      const choices = conflictChoices.value[c.exam_id] || {}
      for (const cmp of detail.comparisons || []) {
        const id = `part-${cmp.part}`
        const ch = choices[id]
        diffEntries.push({
          id,
          label: cmp.label,
          kind: 'part',
          partName: cmp.part,
          before: cmp.official_value,
          after: cmp.local_value,
          badgeText: totalEntries > 1 ? (ch === 'official' ? '官方' : ch === 'local' ? '本地' : '待选') : undefined,
          badgeTone: ch === 'official' ? 'green' : ch === 'local' ? 'amber' : 'neutral',
        })
      }
      for (const cmp of detail.answer_comparisons || []) {
        const slide = buildAnswerSlide(cmp.unit_id, cmp.label, cmp.fields?.length || 0, cmp.official_value, cmp.local_value)
        if (slide) {
          const id = `ans-${cmp.unit_id}`
          const ch = choices[id]
          diffEntries.push({
            id,
            label: cmp.label,
            kind: 'answer',
            before: cmp.official_value,
            after: cmp.local_value,
            slide,
            badgeText: totalEntries > 1 ? (ch === 'official' ? '官方' : ch === 'local' ? '本地' : '待选') : undefined,
            badgeTone: ch === 'official' ? 'green' : ch === 'local' ? 'amber' : 'neutral',
          })
        }
      }
    }
    return {
      key: `cf-${c.exam_id}`,
      examId: c.exam_id,
      examTitle: c.title,
      subtitle,
      action: 'modified',
      actionLabel: c.replaced_official_exam ? '重建冲突' : '存在冲突',
      badgeClass: 'red',
      categoryLabel,
      moduleLabel,
      canExpand: true,
      diffEntries: diffEntries.length ? diffEntries : undefined,
      diffsLoaded: Boolean(detail),
    }
  })
})

function conflictEntryCount(examId: string): number {
  const detail = conflictDetailCache.value[examId]
  if (!detail) return 0
  return (detail.comparisons?.length || 0) + (detail.answer_comparisons?.length || 0)
}

function conflictDecidedCount(examId: string): number {
  const detail = conflictDetailCache.value[examId]
  if (!detail) return 0
  const choices = conflictChoices.value[examId] || {}
  let count = 0
  for (const cmp of detail.comparisons || []) {
    if (choices[`part-${cmp.part}`]) count += 1
  }
  for (const cmp of detail.answer_comparisons || []) {
    if (choices[`ans-${cmp.unit_id}`]) count += 1
  }
  return count
}

function getConflictChoice(examId: string, entryId: string): 'official' | 'local' | undefined {
  return conflictChoices.value[examId]?.[entryId]
}

async function chooseConflictSide(examId: string, entryId: string, side: 'official' | 'local') {
  if (busy.value) return
  if (conflictEntryCount(examId) <= 1) {
    await resolve(examId, side === 'official' ? 'use_official' : 'keep_local')
    return
  }
  conflictChoices.value = {
    ...conflictChoices.value,
    [examId]: {
      ...(conflictChoices.value[examId] || {}),
      [entryId]: side,
    },
  }
}

async function submitConflictChoices(examId: string) {
  const detail = conflictDetailCache.value[examId]
  if (!detail) return
  const choices = conflictChoices.value[examId] || {}
  const allSides: ('official' | 'local')[] = []
  const merged_parts: Record<string, unknown> = {}
  const merged_answers: Record<string, unknown> = {}

  for (const cmp of detail.comparisons || []) {
    const side = choices[`part-${cmp.part}`]
    if (!side) {
      showWarn('尚有未决策模块', `请先为「${cmp.label}」选择采用官方版或保留本地版。`)
      return
    }
    allSides.push(side)
    merged_parts[cmp.part] = side === 'official' ? cmp.official_value : cmp.local_value
  }
  for (const cmp of detail.answer_comparisons || []) {
    const side = choices[`ans-${cmp.unit_id}`]
    if (!side) {
      showWarn('尚有未决策模块', `请先为「${cmp.label}」选择采用官方版或保留本地版。`)
      return
    }
    allSides.push(side)
    merged_answers[cmp.unit_id] = side === 'official' ? cmp.official_value : cmp.local_value
  }

  if (allSides.length && allSides.every(s => s === 'official')) {
    await resolve(examId, 'use_official')
    return
  }
  if (allSides.length && allSides.every(s => s === 'local')) {
    await resolve(examId, 'keep_local')
    return
  }
  await resolve(
    examId,
    'manual_merge',
    Object.keys(merged_parts).length ? merged_parts : undefined,
    Object.keys(merged_answers).length ? merged_answers : undefined,
  )
}

async function toggleConflictCard(card: ChangeCardItem) {
  expandedLocalKey.value = null
  expandedUpstreamKey.value = null
  if (expandedConflictKey.value === card.key) {
    expandedConflictKey.value = null
    return
  }
  let detail = conflictDetailCache.value[card.examId]
  if (!detail) {
    if (loadingConflictKey.value) return
    loadingConflictKey.value = card.key
    try {
      detail = await communityApi.conflictDetail(card.examId)
      conflictDetailCache.value = {
        ...conflictDetailCache.value,
        [card.examId]: detail,
      }
    } catch (e) {
      showError('读取冲突详情失败', (e as Error).message)
      return
    } finally {
      loadingConflictKey.value = null
    }
  }
  expandedConflictKey.value = card.key
}

function toggleDiffExpand(key: string) {
  expandedDiffKeys.value = {
    ...expandedDiffKeys.value,
    [key]: !expandedDiffKeys.value[key],
  }
}

function fmtValue(v: unknown): string {
  if (v === null || v === undefined) return '（空）'
  return typeof v === 'string' ? v : JSON.stringify(v, null, 2)
}

function fmtBytes(n: number | undefined): string {
  const bytes = Number(n || 0)
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`
}

async function loadAll() {
  try {
    const [st, cf] = await Promise.all([communityApi.syncStatus(), communityApi.conflicts()])
    status.value = st
    conflicts.value = cf.items
    if (st.last_check_summary) checkResult.value = st.last_check_summary
  } catch (e) {
    showError('读取同步状态失败', (e as Error).message)
  }
}

async function checkUpdates() {
  checking.value = true
  try {
    upstreamExamDiffCache.value = {}
    expandedUpstreamKey.value = null
    checkResult.value = await communityApi.syncCheck()
    await loadAll()
    showSuccess(
      '检查更新完成',
      checkResult.value.has_updates
        ? `发现官方新大版本 ${checkResult.value.upstream_release_version || checkResult.value.upstream_release_id || ''}`
        : '当前本地题库已是最新官方版本。',
    )
  } catch (e) {
    showError('检查更新失败', (e as Error).message)
  } finally {
    checking.value = false
  }
}

const PULL_MEDIA_OPTIONS: { key: 'exam_pdf' | 'answer_pdf' | 'audio'; label: string }[] = [
  { key: 'exam_pdf', label: '原卷 PDF' },
  { key: 'answer_pdf', label: '答案 PDF' },
  { key: 'audio', label: '听力音频' },
]

function mediaTypePendingInfo(mtype: 'exam_pdf' | 'answer_pdf' | 'audio') {
  return checkResult.value?.media_pending_by_type?.[mtype] ?? null
}

function openPullDialog() {
  pullMediaSelection.value = { exam_pdf: false, answer_pdf: false, audio: false }
  pullDialogOpen.value = true
}

async function confirmFullPull() {
  const selected = PULL_MEDIA_OPTIONS.filter(o => pullMediaSelection.value[o.key]).map(o => o.key)
  pullDialogOpen.value = false
  await pullUpdates({ include_exam_data: true, media_types: selected })
}

function stopProgressPolling() {
  if (progressTimer !== null) {
    clearInterval(progressTimer)
    progressTimer = null
  }
}

function startProgressPolling() {
  stopProgressPolling()
  progressTimer = setInterval(async () => {
    try {
      const st = await communityApi.syncStatus()
      if (st.sync_progress?.running) {
        syncProgress.value = st.sync_progress
      }
    } catch {
      // ignore transient polling error
    }
  }, 600)
}

const progressPercent = computed(() => {
  const p = syncProgress.value
  if (!p || !p.running) return 0
  if (p.total_bytes > 0) return Math.min(100, Math.round((p.completed_bytes / p.total_bytes) * 100))
  if (p.total_files > 0) return Math.min(100, Math.round((p.completed_files / p.total_files) * 100))
  return 0
})

async function pullUpdates(
  options?:
    | string[]
    | {
        exam_ids?: string[]
        include_exam_data?: boolean
        media_types?: ('exam_pdf' | 'answer_pdf' | 'audio')[]
      },
) {
  pulling.value = true
  syncProgress.value = {
    running: true,
    phase: 'exams',
    total_files: 0,
    completed_files: 0,
    total_bytes: 0,
    completed_bytes: 0,
    current_file: '正在连接上游…',
  }
  startProgressPolling()
  try {
    pullResult.value = await communityApi.syncPull(options)
    upstreamExamDiffCache.value = {}
    expandedUpstreamKey.value = null
    await loadAll()
    window.dispatchEvent(new Event('exam-catalogue-changed'))
    const c = pullResult.value.counts
    const isMediaOnly = !Array.isArray(options) && options?.include_exam_data === false
    const mediaPart = (c.media_downloaded || c.media_removed || c.media_errors)
      ? `媒体下载 ${c.media_downloaded || 0} 个（${fmtBytes(c.media_downloaded_bytes)}）、跳过已同步 ${c.media_skipped || 0} 个${c.media_removed ? `、清理旧文件 ${c.media_removed} 个` : ''}${c.media_errors ? `、失败 ${c.media_errors} 个` : ''}`
      : (c.media_skipped ? `媒体均已是最新（跳过 ${c.media_skipped} 个）` : '')
    const replacedPart = c.replaced ? `（含重建替换 ${c.replaced}）` : ''
    const msg = isMediaOnly
      ? `文件拉取完成：${mediaPart || '无需下载'}。`
      : `同步完成：新增 ${c.added}、更新 ${c.updated}${replacedPart}、自动合并 ${c.auto_merged}、自动吸收 ${c.auto_absorbed}、冲突 ${c.conflicts}、删除 ${c.deleted}${mediaPart ? `；${mediaPart}` : ''}。`
    if (c.conflicts > 0 || (c.media_errors || 0) > 0) showWarn('同步完成（存在需处理项）', msg)
    else showSuccess('同步完成', msg)
  } catch (e) {
    showError('拉取官方大版本失败', (e as Error).message)
  } finally {
    stopProgressPolling()
    syncProgress.value = null
    pulling.value = false
  }
}

async function resolve(
  examId: string,
  action: 'use_official' | 'keep_local' | 'manual_merge',
  merged_parts?: Record<string, unknown>,
  merged_answers?: Record<string, unknown>,
) {
  actionBusy.value = true
  try {
    await communityApi.resolveConflict(examId, { action, merged_parts, merged_answers })
    expandedConflictKey.value = null
    const nextCache = { ...conflictDetailCache.value }
    delete nextCache[examId]
    conflictDetailCache.value = nextCache
    const nextChoices = { ...conflictChoices.value }
    delete nextChoices[examId]
    conflictChoices.value = nextChoices
    await loadAll()
    window.dispatchEvent(new Event('exam-catalogue-changed'))
    showSuccess(
      '冲突已解决',
      action === 'use_official'
        ? '已采用官方新版处理冲突项（非冲突本地修改已保留）。'
        : action === 'keep_local'
          ? '已保留本地版本并忽略当前官方版本提醒。'
          : '已按所选模块方案完成合并并解除冲突。',
    )
  } catch (e) {
    showError('解决冲突失败', (e as Error).message)
  } finally {
    actionBusy.value = false
  }
}

async function revertNoticedExam(examId: string) {
  actionBusy.value = true
  try {
    await communityApi.revertOverride(examId)
    await loadAll()
    window.dispatchEvent(new Event('exam-catalogue-changed'))
    showSuccess('已切换回官方版本', `已将 ${examId} 切回官方最新版。`)
  } catch (e) {
    showError('切回官方版本失败', (e as Error).message)
  } finally {
    actionBusy.value = false
  }
}

onMounted(() => { void loadAll() })
onUnmounted(() => { stopProgressPolling() })
</script>

<template>
  <section class="community-page" :class="{ 'is-diff-focused': isDiffFocused }">
    <div class="community-header">
      <div>
        <h1>版本同步与冲突解决</h1>
        <p>双层隔离存储：官方基线（official）只读更新，本地修订（local）安全保护、无冲突自动合并。</p>
      </div>
      <div class="community-actions">
        <button class="secondary-button" :disabled="busy" @click="checkUpdates">
          <Icon name="refresh" :class="{ 'sync-icon-spin': checking }" />{{ checking ? '正在检查更新…' : '检查更新' }}
        </button>
        <button class="primary-button" :disabled="busy" @click="openPullDialog">
          <Icon name="sync" :class="{ 'sync-icon-spin': pulling }" />{{ pulling ? '正在拉取同步…' : '一键拉取官方大版本' }}
        </button>
      </div>
    </div>

    <div v-if="pulling && syncProgress" class="comm-banner sync-progress-banner" role="status" aria-live="polite">
      <div class="sync-progress-head">
        <strong>
          {{
            syncProgress.phase === 'media'
              ? `正在同步媒体文件（${syncProgress.completed_files} / ${syncProgress.total_files}）`
              : syncProgress.phase === 'domains'
                ? '正在更新社区元数据…'
                : '正在同步试卷与答案数据…'
          }}
        </strong>
        <span v-if="syncProgress.total_bytes > 0" class="small muted">
          {{ fmtBytes(syncProgress.completed_bytes) }} / {{ fmtBytes(syncProgress.total_bytes) }}（{{ progressPercent }}%）
        </span>
      </div>
      <div v-if="syncProgress.total_files > 0" class="sync-progress-track">
        <div class="sync-progress-fill" :style="{ width: `${progressPercent}%` }" />
      </div>
      <div v-if="syncProgress.current_file" class="small muted sync-progress-file">当前：{{ syncProgress.current_file }}</div>
    </div>

    <div v-if="status" class="comm-grid-4">
      <div class="comm-kpi">
        <div class="comm-kpi-label">当前官方大版本</div>
        <div class="comm-kpi-value" style="font-size:18px">{{ status.official_release_version || status.official_release_id || '尚未初始化' }}</div>
        <div v-if="status.official_release_version && status.official_release_id" class="small muted">{{ status.official_release_id }}</div>
      </div>
      <div class="comm-kpi"><div class="comm-kpi-label">官方基线试卷</div><div class="comm-kpi-value">{{ status.official_exam_count }}</div></div>
      <div class="comm-kpi">
        <div class="comm-kpi-label">本地修改 / 答案与媒体</div>
        <div class="comm-kpi-value">{{ status.local_modified_count + (status.local_answer_exam_count || 0) + (status.local_media_exam_count || 0) }}</div>
        <div class="small muted">正文 {{ status.local_modified_count }} · 答案 {{ status.local_answer_exam_count || 0 }} · 媒体 {{ status.local_media_exam_count || 0 }} 卷</div>
      </div>
      <div class="comm-kpi"><div class="comm-kpi-label">待解决同步冲突</div><div class="comm-kpi-value" :style="{ color: status.conflict_count ? '#a12c2c' : undefined }">{{ status.conflict_count }}</div></div>
    </div>

    <ChangeDiffCardGrid
      v-if="localChangeCards.length"
      title="本地修改与答案变更"
      :cards="localChangeCards"
      :expanded-key="expandedLocalKey"
      before-label="官方基线"
      after-label="本地修改"
      empty-filtered-text="没有符合当前筛选条件的本地变更。"
      @toggle="toggleLocalCard"
    />

    <div v-if="status?.last_patch_notices?.length" class="comm-card">
      <h3>社区补丁状态联动提醒</h3>
      <div class="comm-list" style="margin-top:10px">
        <div v-for="n in status.last_patch_notices" :key="n.exam_id + n.patch_id" class="comm-banner warn" style="display:flex;justify-content:space-between;align-items:center;gap:12px">
          <span><strong>{{ n.exam_id }}</strong>（{{ n.patch_id }}）：{{ n.message }}</span>
          <button class="secondary-button" :disabled="busy" @click="revertNoticedExam(n.exam_id)">一键切回官方新版</button>
        </div>
      </div>
    </div>

    <ChangeDiffCardGrid
      v-if="checkResult"
      title="上游版本比对摘要"
      :cards="upstreamChangeCards"
      :expanded-key="expandedUpstreamKey"
      :loading-key="loadingUpstreamKey"
      before-label="本地官方基线"
      after-label="官方新版"
      empty-filtered-text="没有符合当前筛选条件的上游变更。"
      empty-text="当前本地题库与上游官方版本一致，无待同步变更。"
      @toggle="toggleUpstreamCard"
    >
      <template #header-badge>
        <span class="comm-badge" :class="checkResult.has_updates ? 'amber' : 'green'">
          {{ checkResult.has_updates ? '有可用更新' : '已是最新' }}
        </span>
      </template>
      <template #header-meta>
        <div class="upstream-meta-bar">
          <p class="muted small">
            上游大版本：{{ checkResult.upstream_release_version || checkResult.upstream_release_id || '无' }}<template v-if="checkResult.upstream_release_version && checkResult.upstream_release_id">（{{ checkResult.upstream_release_id }}）</template>
            · 检查时间：{{ formatTime(checkResult.checked_at) }}
          </p>
          <p v-if="checkResult.upstream_note" class="small">发布说明：{{ checkResult.upstream_note }}</p>
          <p v-if="(checkResult.media_pending_count || 0) > 0 || (checkResult.media_removed_count || 0) > 0" class="small">
            媒体增量变更：待下载 <strong>{{ checkResult.media_pending_count || 0 }}</strong> 个文件（{{ fmtBytes(checkResult.media_pending_bytes) }}，新增 {{ checkResult.media_added_count || 0 }} / 替换 {{ checkResult.media_updated_count || 0 }}）<template v-if="checkResult.media_removed_count"> · 待清理 {{ checkResult.media_removed_count }} 个</template>
          </p>
        </div>
      </template>
      <template #card-actions="{ card }">
        <button
          v-if="card.mediaType && card.action !== 'removed'"
          type="button"
          class="secondary-button cdg-pull-btn"
          :disabled="busy"
          @click="pullUpdates({ exam_ids: [card.examId], include_exam_data: false, media_types: [card.mediaType] })"
        >
          拉取此文件
        </button>
        <button
          v-else-if="card.action === 'modified' || card.action === 'added'"
          type="button"
          class="secondary-button cdg-pull-btn"
          :disabled="busy"
          @click="pullUpdates({ exam_ids: [card.examId], include_exam_data: true })"
        >
          仅拉取此卷
        </button>
      </template>
    </ChangeDiffCardGrid>

    <div v-if="(pullResult?.updated_details?.length || status?.last_pull_summary?.updated_details?.length)" class="comm-card">
      <div>
        <h2>最近一次拉取变动明细（{{ pullResult?.release_version || status?.last_pull_summary?.release_version || '官方更新' }}）</h2>
        <p class="muted small">同步时间：{{ formatTime(pullResult?.synced_at || status?.last_pull_summary?.synced_at) }}</p>
      </div>
      <div class="comm-list" style="margin-top:10px">
        <div v-for="ud in (pullResult?.updated_details || status?.last_pull_summary?.updated_details || [])" :key="'ud-' + ud.exam_id" class="comm-diff-item">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
            <div>
              <span class="comm-badge" :class="ud.outcome === 'conflict' ? 'red' : ud.outcome === 'replaced' ? 'amber' : 'green'">{{ ud.outcome === 'conflict' ? '存在冲突' : ud.outcome === 'replaced' ? '已重建替换' : ud.outcome === 'auto_merged' ? '自动合并' : ud.outcome === 'auto_absorbed' ? '已吸收' : '已更新' }}</span>
              <strong> {{ ud.title }}</strong>
              <span v-if="ud.to_version" class="muted small">（{{ ud.from_version || '旧版' }} → {{ ud.to_version }}）</span>
              <span v-if="ud.changed_part_labels.length" class="muted small"> · 正文：{{ ud.changed_part_labels.join('、') }}</span>
              <span v-if="ud.changed_answer_labels.length" class="muted small"> · 答案：{{ ud.changed_answer_labels.join('、') }}</span>
              <span v-if="ud.changed_media_labels?.length" class="muted small"> · 媒体：{{ ud.changed_media_labels.join('、') }}</span>
            </div>
            <button
              v-if="ud.part_diffs.length || ud.answer_diffs.length || ud.media_diffs?.length"
              class="secondary-button"
              @click="toggleDiffExpand('pull-' + ud.exam_id)"
            >
              {{ expandedDiffKeys['pull-' + ud.exam_id] ? '收起详情' : '查看变更详情' }}
            </button>
          </div>
          <div v-if="expandedDiffKeys['pull-' + ud.exam_id]" class="comm-diff-detail-list">
            <div v-for="pd in ud.part_diffs" :key="'pp-' + ud.exam_id + pd.part" class="comm-diff-sub">
              <div class="small"><strong>[正文] {{ pd.summary }}</strong></div>
              <div v-for="(fd, idx) in pd.fields" :key="idx" class="comm-diff-field-row">
                <code class="small">{{ fd.path }}</code>
                <div class="comm-diff-before">更新前：{{ fmtValue(fd.before) }}</div>
                <div class="comm-diff-after">更新后：{{ fmtValue(fd.after) }}</div>
              </div>
            </div>
            <div v-for="ad in ud.answer_diffs" :key="'pa-' + ud.exam_id + ad.unit_id" class="comm-diff-sub">
              <div class="small"><strong>[答案] {{ ad.summary }}</strong></div>
              <template v-if="ad.change_type === 'modified'">
                <div v-for="(fd, idx) in ad.fields" :key="idx" class="comm-diff-field-row">
                  <code class="small">{{ fd.path }}</code>
                  <div class="comm-diff-before">更新前：{{ fmtValue(fd.before) }}</div>
                  <div class="comm-diff-after">更新后：{{ fmtValue(fd.after) }}</div>
                </div>
              </template>
            </div>
            <div v-for="md in ud.media_diffs || []" :key="'pm-' + ud.exam_id + md.media_type" class="comm-diff-sub">
              <div class="small"><strong>[媒体] {{ md.summary }}</strong></div>
              <div v-if="md.before" class="comm-diff-before">更新前：{{ md.before.filename }}（{{ fmtBytes(md.before.size) }}，{{ md.before.sha256 }}）</div>
              <div v-if="md.after" class="comm-diff-after">更新后：{{ md.after.filename }}（{{ fmtBytes(md.after.size) }}，{{ md.after.sha256 }}）</div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <ChangeDiffCardGrid
      title="同步冲突处理"
      :cards="conflictChangeCards"
      :expanded-key="expandedConflictKey"
      :loading-key="loadingConflictKey"
      before-label="官方新版"
      after-label="您的本地修改"
      empty-filtered-text="没有符合当前筛选条件的同步冲突。"
      empty-text="当前没有需要手动决策的版本冲突。"
      @toggle="toggleConflictCard"
    >
      <template #before-head-action="{ card, currentEntry }">
        <button
          v-if="currentEntry"
          type="button"
          class="conflict-side-btn"
          :class="{ 'is-selected': getConflictChoice(card.examId, currentEntry.id) === 'official' }"
          :disabled="busy"
          @click="chooseConflictSide(card.examId, currentEntry.id, 'official')"
        >
          {{
            conflictEntryCount(card.examId) <= 1
              ? '采用官方新版'
              : getConflictChoice(card.examId, currentEntry.id) === 'official'
                ? '✓ 已选官方版'
                : '采用此项官方版'
          }}
        </button>
      </template>
      <template #after-head-action="{ card, currentEntry }">
        <button
          v-if="currentEntry"
          type="button"
          class="conflict-side-btn"
          :class="{ 'is-selected': getConflictChoice(card.examId, currentEntry.id) === 'local' }"
          :disabled="busy"
          @click="chooseConflictSide(card.examId, currentEntry.id, 'local')"
        >
          {{
            conflictEntryCount(card.examId) <= 1
              ? '保留本地修改'
              : getConflictChoice(card.examId, currentEntry.id) === 'local'
                ? '✓ 已选本地版'
                : '保留此项本地版'
          }}
        </button>
      </template>
      <template #diff-extra="{ card }">
        <div v-if="conflictEntryCount(card.examId) > 1" class="conflict-resolve-bar">
          <span class="small muted">
            已决策 <strong>{{ conflictDecidedCount(card.examId) }} / {{ conflictEntryCount(card.examId) }}</strong> 个冲突模块
          </span>
          <div class="conflict-resolve-actions">
            <button type="button" class="secondary-button" :disabled="busy" @click="resolve(card.examId, 'use_official')">全部采用官方</button>
            <button type="button" class="secondary-button" :disabled="busy" @click="resolve(card.examId, 'keep_local')">全部保留本地</button>
            <button
              type="button"
              class="primary-button"
              :disabled="busy || conflictDecidedCount(card.examId) < conflictEntryCount(card.examId)"
              @click="submitConflictChoices(card.examId)"
            >
              应用所选方案
            </button>
          </div>
        </div>
      </template>
    </ChangeDiffCardGrid>

    <div v-if="pullDialogOpen" class="pull-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="pull-dialog-title" @click.self="pullDialogOpen = false">
      <div class="pull-modal">
        <div class="pull-modal-head">
          <h3 id="pull-dialog-title">拉取官方大版本</h3>
          <button type="button" class="icon-button" aria-label="关闭" @click="pullDialogOpen = false">
            <Icon name="close" />
          </button>
        </div>
        <p class="small muted pull-modal-desc">
          默认同步全部<strong>试卷正文与官方答案</strong>。以下大体积媒体文件默认不勾选，可按需勾选：
        </p>
        <div class="pull-media-list">
          <label v-for="opt in PULL_MEDIA_OPTIONS" :key="opt.key" class="pull-media-option">
            <input v-model="pullMediaSelection[opt.key]" type="checkbox" />
            <span class="pull-media-name">{{ opt.label }}</span>
            <span class="small muted pull-media-stat">
              <template v-if="mediaTypePendingInfo(opt.key)?.pending_count">
                待下载 {{ mediaTypePendingInfo(opt.key)?.pending_count }} 个（{{ fmtBytes(mediaTypePendingInfo(opt.key)?.pending_bytes) }}）
              </template>
              <template v-else-if="checkResult?.media_pending_by_type">
                已是最新
              </template>
              <template v-else>
                按需增量同步
              </template>
            </span>
          </label>
        </div>
        <p class="small muted pull-modal-hint">
          提示：未勾选的媒体类型中，若本地官方旧文件与新版不一致将自动清理（不影响本地自上传文件），后续可随时按需单独补拉。
        </p>
        <div class="pull-modal-actions">
          <button type="button" class="secondary-button" @click="pullDialogOpen = false">取消</button>
          <button type="button" class="primary-button" :disabled="busy" @click="confirmFullPull">开始拉取</button>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.sync-icon-spin {
  animation: sync-icon-spin 0.9s linear infinite;
}
@keyframes sync-icon-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}
.upstream-meta-bar {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.cdg-pull-btn {
  padding: 3px 9px;
  font-size: 11.5px;
}
.conflict-side-btn {
  padding: 3px 10px;
  border-radius: 6px;
  border: 1px solid currentColor;
  background: #fff;
  color: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.16s ease, color 0.16s ease, border-color 0.16s ease;
}
.conflict-side-btn:hover:not(:disabled) {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.conflict-side-btn.is-selected {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.conflict-side-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.conflict-resolve-bar {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.conflict-resolve-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}
.sync-progress-banner {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.sync-progress-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.sync-progress-track {
  height: 6px;
  border-radius: 999px;
  background: rgba(31, 92, 67, 0.14);
  overflow: hidden;
}
.sync-progress-fill {
  height: 100%;
  background: var(--green);
  border-radius: 999px;
  transition: width 0.25s ease;
}
.sync-progress-file {
  overflow-wrap: anywhere;
}
.pull-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(20, 32, 26, 0.42);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  z-index: 1000;
}
.pull-modal {
  width: min(460px, 100%);
  background: var(--paper, #fff);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 18px 20px;
  box-shadow: 0 18px 44px rgba(18, 34, 26, 0.2);
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.pull-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.pull-modal-head h3 {
  margin: 0;
  font-size: 16px;
}
.pull-modal-desc,
.pull-modal-hint {
  margin: 0;
  line-height: 1.55;
}
.pull-media-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.pull-media-option {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: #fafaf6;
  cursor: pointer;
  transition: border-color 0.16s ease, background-color 0.16s ease;
}
.pull-media-option:hover {
  border-color: var(--green);
  background: #f3f7f0;
}
.pull-media-name {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink);
}
.pull-media-stat {
  margin-left: auto;
  font-variant-numeric: tabular-nums;
}
.pull-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 4px;
}
</style>

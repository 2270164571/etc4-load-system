<script setup lang="ts">
import { computed, ref, onMounted } from 'vue'
import type { AnswerResult } from '../../../api/answer-types'
import type { ConflictDetail, ConflictSummary, PatchContentSlide, SyncCheckResult, SyncPullResult, SyncStatus } from '../../../api/community-types'
import type { Part } from '../../../api/types'
import { communityApi } from '../../../api/modules/community'
import { showError, showSuccess, showWarn } from '../../../composables/useFeedbackPopup'
import Icon from '../../../components/Icon.vue'
import SplitCodeDiff from '../../../components/SplitCodeDiff.vue'
import PatchSlideContent from './components/PatchSlideContent.vue'
import ExamPartDiffCards from './components/ExamPartDiffCards.vue'
import { formatTime } from '../../../utils/format'
import './styles/community.css'
import './override/styles/override-modules.css'

const status = ref<SyncStatus | null>(null)
const checkResult = ref<SyncCheckResult | null>(null)
const pullResult = ref<SyncPullResult | null>(null)
const conflicts = ref<ConflictSummary[]>([])
const activeConflict = ref<ConflictDetail | null>(null)
const manualJson = ref<Record<string, string>>({})
const manualAnswerJson = ref<Record<string, string>>({})
const expandedDiffKeys = ref<Record<string, boolean>>({})
const busy = ref(false)
const changeQuery = ref('')
const changeActionFilter = ref<'all' | ChangeAction>('all')
const changeCategoryFilter = ref('all')
const changeExamFilter = ref('all')

type ChangeAction = 'added' | 'modified' | 'removed'

interface LocalChangeCard {
  key: string
  examId: string
  examTitle: string
  action: ChangeAction
  actionLabel: '新增' | '修改' | '删除'
  categoryLabel: string
  moduleLabel: string
  canExpand: boolean
  before?: unknown
  after?: unknown
  partName?: string
  slide?: PatchContentSlide
}

function normalizeAction(raw: string | undefined): ChangeAction {
  if (raw === 'added' || raw === 'removed') return raw
  return 'modified'
}

function actionLabel(action: ChangeAction): '新增' | '修改' | '删除' {
  if (action === 'added') return '新增'
  if (action === 'removed') return '删除'
  return '修改'
}

function actionBadgeClass(action: ChangeAction): string {
  if (action === 'added') return 'green'
  if (action === 'removed') return 'red'
  return 'amber'
}

function mediaCategoryLabel(mediaType: string): string {
  if (mediaType === 'exam_pdf') return '试卷 PDF'
  if (mediaType === 'answer_pdf') return '答案 PDF'
  if (mediaType === 'audio') return '音频'
  return mediaType
}

const localChangeCards = computed<LocalChangeCard[]>(() => {
  const list = status.value?.local_changes || []
  const cards: LocalChangeCard[] = []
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
        partName: pd.part,
      })
    }
    for (const ad of lc.answer_diffs || []) {
      const action = normalizeAction(ad.change_type)
      const partName = (ad.unit_id.split('-')[0] || 'reading_c') as Part
      cards.push({
        key: `lc-ans-${lc.exam_id}-${ad.unit_id}`,
        examId: lc.exam_id,
        examTitle: lc.title,
        action,
        actionLabel: actionLabel(action),
        categoryLabel: '答案数据',
        moduleLabel: ad.label.replace(/答案$/, ''),
        canExpand: action === 'modified' && ad.before !== undefined && ad.after !== undefined,
        before: ad.before,
        after: ad.after,
        slide:
          action === 'modified' && ad.before !== undefined && ad.after !== undefined
            ? {
                id: ad.unit_id,
                part: partName,
                label: ad.label,
                slide_kind: 'answer_unit',
                change_count: ad.change_count,
                before: ad.before,
                answer_result: ad.after as AnswerResult,
              }
            : undefined,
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
      })
    }
  }
  return cards
})

const changeCategoryOptions = computed(() => {
  const set = new Set<string>()
  for (const card of localChangeCards.value) {
    if (card.categoryLabel) set.add(card.categoryLabel)
  }
  return [...set]
})

const changeExamOptions = computed(() => {
  const map = new Map<string, string>()
  for (const card of localChangeCards.value) {
    if (!map.has(card.examId)) map.set(card.examId, card.examTitle)
  }
  return [...map.entries()].map(([id, title]) => ({ id, title }))
})

const hasChangeFilters = computed(
  () =>
    Boolean(changeQuery.value.trim()) ||
    changeActionFilter.value !== 'all' ||
    changeCategoryFilter.value !== 'all' ||
    changeExamFilter.value !== 'all',
)

const filteredLocalChangeCards = computed<LocalChangeCard[]>(() => {
  const q = changeQuery.value.trim().toLowerCase()
  return localChangeCards.value.filter(card => {
    if (changeActionFilter.value !== 'all' && card.action !== changeActionFilter.value) return false
    if (changeCategoryFilter.value !== 'all' && card.categoryLabel !== changeCategoryFilter.value) return false
    if (changeExamFilter.value !== 'all' && card.examId !== changeExamFilter.value) return false
    if (q) {
      const hay = `${card.examTitle} ${card.examId} ${card.categoryLabel} ${card.moduleLabel} ${card.actionLabel}`.toLowerCase()
      if (!hay.includes(q)) return false
    }
    return true
  })
})

function resetChangeFilters() {
  changeQuery.value = ''
  changeActionFilter.value = 'all'
  changeCategoryFilter.value = 'all'
  changeExamFilter.value = 'all'
}

const expandedLocalCardKey = computed(() => {
  for (const card of filteredLocalChangeCards.value) {
    if (card.canExpand && expandedDiffKeys.value[card.key]) return card.key
  }
  return null
})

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
  busy.value = true
  try {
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
    busy.value = false
  }
}

async function pullUpdates(examIds?: string[]) {
  busy.value = true
  try {
    pullResult.value = await communityApi.syncPull(examIds)
    await loadAll()
    window.dispatchEvent(new Event('exam-catalogue-changed'))
    const c = pullResult.value.counts
    const mediaPart = (c.media_downloaded || c.media_removed || c.media_errors)
      ? `；媒体增量下载 ${c.media_downloaded || 0} 个（${fmtBytes(c.media_downloaded_bytes)}）、跳过已同步 ${c.media_skipped || 0} 个${c.media_removed ? `、清理 ${c.media_removed} 个` : ''}${c.media_errors ? `、失败 ${c.media_errors} 个` : ''}`
      : (c.media_skipped ? `；媒体均已是最新（跳过 ${c.media_skipped} 个）` : '')
    const msg = `同步完成：新增 ${c.added}、更新 ${c.updated}、自动合并 ${c.auto_merged}、自动吸收 ${c.auto_absorbed}、冲突 ${c.conflicts}、删除 ${c.deleted}${mediaPart}。`
    if (c.conflicts > 0 || (c.media_errors || 0) > 0) showWarn('同步完成（存在需处理项）', msg)
    else showSuccess('同步完成', msg)
  } catch (e) {
    showError('拉取官方大版本失败', (e as Error).message)
  } finally {
    busy.value = false
  }
}

async function inspectConflict(examId: string) {
  try {
    const detail = await communityApi.conflictDetail(examId)
    activeConflict.value = detail
    const map: Record<string, string> = {}
    for (const cmp of detail.comparisons) {
      map[cmp.part] = JSON.stringify(cmp.local_value ?? cmp.official_value ?? {}, null, 2)
    }
    manualJson.value = map
    const ansMap: Record<string, string> = {}
    for (const cmp of detail.answer_comparisons || []) {
      ansMap[cmp.unit_id] = JSON.stringify(cmp.local_value ?? cmp.official_value ?? {}, null, 2)
    }
    manualAnswerJson.value = ansMap
  } catch (e) {
    showError('读取冲突详情失败', (e as Error).message)
  }
}

async function resolve(examId: string, action: 'use_official' | 'keep_local' | 'manual_merge') {
  busy.value = true
  try {
    let merged_parts: Record<string, unknown> | undefined
    let merged_answers: Record<string, unknown> | undefined
    if (action === 'manual_merge' && activeConflict.value) {
      if (activeConflict.value.comparisons.length) {
        merged_parts = {}
        for (const cmp of activeConflict.value.comparisons) {
          merged_parts[cmp.part] = JSON.parse(manualJson.value[cmp.part] || 'null')
        }
      }
      if ((activeConflict.value.answer_comparisons || []).length) {
        merged_answers = {}
        for (const cmp of activeConflict.value.answer_comparisons || []) {
          merged_answers[cmp.unit_id] = JSON.parse(manualAnswerJson.value[cmp.unit_id] || 'null')
        }
      }
    }
    await communityApi.resolveConflict(examId, { action, merged_parts, merged_answers })
    activeConflict.value = null
    await loadAll()
    window.dispatchEvent(new Event('exam-catalogue-changed'))
    showSuccess(
      '冲突已解决',
      action === 'use_official' ? '已采用官方新版并恢复自动更新。' : action === 'keep_local' ? '已保留本地版本并忽略当前官方版本提醒。' : '已完成手动合并并解除冲突。',
    )
  } catch (e) {
    showError('解决冲突失败', (e as Error).message)
  } finally {
    busy.value = false
  }
}

async function revertNoticedExam(examId: string) {
  busy.value = true
  try {
    await communityApi.revertOverride(examId)
    await loadAll()
    window.dispatchEvent(new Event('exam-catalogue-changed'))
    showSuccess('已切换回官方版本', `已将 ${examId} 切回官方最新版。`)
  } catch (e) {
    showError('切回官方版本失败', (e as Error).message)
  } finally {
    busy.value = false
  }
}

onMounted(() => { void loadAll() })
</script>

<template>
  <section class="community-page" :class="{ 'is-diff-focused': Boolean(expandedLocalCardKey) }">
    <div class="community-header">
      <div>
        <h1>版本同步与冲突解决</h1>
        <p>双层隔离存储：官方基线（official）只读更新，本地修订（local）安全保护、无冲突自动合并。</p>
      </div>
      <div class="community-actions">
        <button class="secondary-button" :disabled="busy" @click="checkUpdates"><Icon name="refresh" />检查更新</button>
        <button class="primary-button" :disabled="busy" @click="pullUpdates()"><Icon name="sync" />一键拉取官方大版本</button>
      </div>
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

    <div v-if="localChangeCards.length" class="comm-card is-local-changes-card">
      <div class="comm-section-head comm-change-head">
        <h2>
          本地修改与答案变更（{{
            hasChangeFilters ? `${filteredLocalChangeCards.length} / ${localChangeCards.length}` : localChangeCards.length
          }} 项）
        </h2>
        <div class="comm-change-toolbar" role="search" aria-label="筛选本地修改与答案变更">
          <label class="comm-change-search">
            <Icon name="search" />
            <input
              v-model="changeQuery"
              type="search"
              placeholder="搜索试卷、ID、模块或类别"
              aria-label="搜索本地修改与答案变更"
            />
          </label>
          <select v-model="changeActionFilter" aria-label="按变更类型筛选">
            <option value="all">全部操作</option>
            <option value="added">新增</option>
            <option value="modified">修改</option>
            <option value="removed">删除</option>
          </select>
          <select v-model="changeCategoryFilter" aria-label="按内容类别筛选">
            <option value="all">全部类别</option>
            <option v-for="cat in changeCategoryOptions" :key="cat" :value="cat">{{ cat }}</option>
          </select>
          <select v-model="changeExamFilter" aria-label="按试卷筛选">
            <option value="all">全部试卷</option>
            <option v-for="ex in changeExamOptions" :key="ex.id" :value="ex.id">{{ ex.title }}</option>
          </select>
          <button v-if="hasChangeFilters" type="button" class="text-button" @click="resetChangeFilters">
            清除筛选
          </button>
        </div>
      </div>
      <div v-if="!filteredLocalChangeCards.length" class="comm-change-empty">
        <span>没有符合当前筛选条件的本地变更。</span>
        <button type="button" class="secondary-button" @click="resetChangeFilters">清除筛选</button>
      </div>
      <div v-else class="comm-change-grid" :class="{ 'has-expanded': Boolean(expandedLocalCardKey) }">
        <article
          v-for="card in filteredLocalChangeCards"
          v-show="!expandedLocalCardKey || expandedLocalCardKey === card.key"
          :key="card.key"
          class="comm-change-card"
          :class="{
            'is-clickable': card.canExpand,
            'is-expanded': card.canExpand && expandedDiffKeys[card.key],
          }"
          :role="card.canExpand ? 'button' : undefined"
          :tabindex="card.canExpand ? 0 : undefined"
          :aria-expanded="card.canExpand ? Boolean(expandedDiffKeys[card.key]) : undefined"
          @click="card.canExpand && toggleDiffExpand(card.key)"
          @keydown.enter.prevent="card.canExpand && toggleDiffExpand(card.key)"
          @keydown.space.prevent="card.canExpand && toggleDiffExpand(card.key)"
        >
          <div class="comm-change-card-exam">
            <div class="comm-change-card-title">
              <strong>{{ card.examTitle }}</strong>
              <span class="muted small">{{ card.examId }}</span>
            </div>
          </div>
          <div class="comm-change-card-bottom">
            <div class="comm-change-tags">
              <span class="comm-badge" :class="actionBadgeClass(card.action)">{{ card.actionLabel }}</span>
              <span class="comm-cat-pill">{{ card.categoryLabel }}</span>
              <span v-if="card.moduleLabel" class="comm-mod-pill">{{ card.moduleLabel }}</span>
            </div>
            <span v-if="card.canExpand" class="comm-expand-hint">
              {{ expandedDiffKeys[card.key] ? '点击收起详情' : '点击查看详情' }}
            </span>
          </div>
          <div v-if="card.canExpand && expandedDiffKeys[card.key]" class="comm-change-card-diff" @click.stop>
            <template v-if="card.partName || card.slide">
              <div class="sync-diff-legend">
                <span class="sync-diff-legend-item"><i class="sync-diff-dot is-added" />新增</span>
                <span class="sync-diff-legend-item"><i class="sync-diff-dot is-modified" />修改</span>
                <span class="sync-diff-legend-item"><i class="sync-diff-dot is-removed" />删除</span>
              </div>
              <div class="sync-compare-grid">
                <section class="sync-diff-col">
                  <header class="sync-diff-col-head is-before">官方基线</header>
                  <div class="sync-diff-col-scroll">
                    <ExamPartDiffCards
                      v-if="card.partName"
                      :part="card.partName"
                      :data="card.before"
                      :compare-data="card.after"
                      :exam-id="card.examId"
                      variant="before"
                    />
                    <PatchSlideContent v-else-if="card.slide" :slide="card.slide" variant="before" highlight-diff />
                  </div>
                </section>
                <section class="sync-diff-col">
                  <header class="sync-diff-col-head is-after">本地修改</header>
                  <div class="sync-diff-col-scroll">
                    <ExamPartDiffCards
                      v-if="card.partName"
                      :part="card.partName"
                      :data="card.after"
                      :compare-data="card.before"
                      :exam-id="card.examId"
                      variant="after"
                    />
                    <PatchSlideContent v-else-if="card.slide" :slide="card.slide" variant="after" highlight-diff />
                  </div>
                </section>
              </div>
            </template>
            <SplitCodeDiff
              v-else
              :before="card.before"
              :after="card.after"
              left-label="官方基线"
              right-label="本地修改"
            />
          </div>
        </article>
      </div>
    </div>

    <div v-if="status?.last_patch_notices?.length" class="comm-card">
      <h3>社区补丁状态联动提醒</h3>
      <div class="comm-list" style="margin-top:10px">
        <div v-for="n in status.last_patch_notices" :key="n.exam_id + n.patch_id" class="comm-banner warn" style="display:flex;justify-content:space-between;align-items:center;gap:12px">
          <span><strong>{{ n.exam_id }}</strong>（{{ n.patch_id }}）：{{ n.message }}</span>
          <button class="secondary-button" :disabled="busy" @click="revertNoticedExam(n.exam_id)">一键切回官方新版</button>
        </div>
      </div>
    </div>

    <div v-if="checkResult" class="comm-card">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
        <div>
          <h2>上游版本比对摘要</h2>
          <p class="muted small">上游大版本：{{ checkResult.upstream_release_version || checkResult.upstream_release_id || '无' }}<template v-if="checkResult.upstream_release_version && checkResult.upstream_release_id">（{{ checkResult.upstream_release_id }}）</template> · 检查时间：{{ formatTime(checkResult.checked_at) }}</p>
        </div>
        <span class="comm-badge" :class="checkResult.has_updates ? 'amber' : 'green'">{{ checkResult.has_updates ? '有可用更新' : '已是最新' }}</span>
      </div>
      <p v-if="checkResult.upstream_note" class="small" style="margin-top:8px">发布说明：{{ checkResult.upstream_note }}</p>
      <p v-if="(checkResult.media_pending_count || 0) > 0 || (checkResult.media_removed_count || 0) > 0" class="small" style="margin-top:6px">
        媒体增量变更：待下载 <strong>{{ checkResult.media_pending_count || 0 }}</strong> 个文件（{{ fmtBytes(checkResult.media_pending_bytes) }}，新增 {{ checkResult.media_added_count || 0 }} / 替换 {{ checkResult.media_updated_count || 0 }}）<template v-if="checkResult.media_removed_count"> · 待清理 {{ checkResult.media_removed_count }} 个</template>
      </p>
      <div v-if="checkResult.added.length || checkResult.modified.length || checkResult.deleted.length" class="comm-list" style="margin-top:12px">
        <div v-for="item in checkResult.added" :key="'a-' + item.exam_id" class="comm-diff-item">
          <span class="comm-badge green">新增</span> <strong>{{ item.title }}</strong>（{{ item.version || `v${item.revision}` }}）
          <span v-if="item.changed_answer_labels?.length" class="comm-badge neutral" style="margin-left:6px">含官方答案：{{ item.changed_answer_labels.join('、') }}</span>
          <span class="muted small"> {{ item.changelog }}</span>
        </div>
        <div v-for="item in checkResult.modified" :key="'m-' + item.exam_id" class="comm-diff-item">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
            <div>
              <span class="comm-badge" :class="item.will_conflict ? 'red' : 'amber'">{{ item.will_conflict ? '预计冲突' : '更新' }}</span>
              <strong> {{ item.title }}</strong>（{{ item.local_version || `v${item.local_revision}` }} → {{ item.upstream_version || `v${item.upstream_revision}` }}）
              <span v-if="(item.changed_part_labels?.length || item.changed_parts.length)" class="muted small"> · 正文变动：{{ (item.changed_part_labels?.length ? item.changed_part_labels : item.changed_parts).join('、') }}</span>
              <span v-if="(item.changed_answer_labels?.length || item.changed_answer_units?.length)" class="muted small"> · 答案变动：{{ (item.changed_answer_labels?.length ? item.changed_answer_labels : item.changed_answer_units)?.join('、') }}</span>
              <span v-if="item.changed_media_labels?.length" class="muted small"> · 媒体变动：{{ item.changed_media_labels.join('、') }}</span>
              <div v-if="item.changelog || item.answer_changelog || item.media_changelog" class="muted small">
                {{ [item.changelog, item.answer_changelog && (!item.changelog || !item.changelog.includes(item.answer_changelog)) ? item.answer_changelog : '', item.media_changelog && (!item.changelog || !item.changelog.includes(item.media_changelog)) ? item.media_changelog : ''].filter(Boolean).join('；') }}
              </div>
            </div>
            <div class="community-actions">
              <button
                v-if="item.part_diffs?.length || item.answer_diffs?.length || item.media_diffs?.length"
                class="secondary-button"
                @click="toggleDiffExpand('chk-' + item.exam_id)"
              >
                {{ expandedDiffKeys['chk-' + item.exam_id] ? '收起修改详情' : '查看修改详情' }}
              </button>
              <button class="secondary-button" :disabled="busy" @click="pullUpdates([item.exam_id])">仅拉取此卷</button>
            </div>
          </div>
          <div v-if="expandedDiffKeys['chk-' + item.exam_id]" class="comm-diff-detail-list">
            <div v-for="pd in item.part_diffs || []" :key="'cp-' + item.exam_id + pd.part" class="comm-diff-sub">
              <div class="small"><strong>[正文] {{ pd.summary }}</strong></div>
              <div v-for="(fd, idx) in pd.fields" :key="idx" class="comm-diff-field-row">
                <code class="small">{{ fd.path }}</code>
                <div class="comm-diff-before">旧版：{{ fmtValue(fd.before) }}</div>
                <div class="comm-diff-after">新版：{{ fmtValue(fd.after) }}</div>
              </div>
            </div>
            <div v-for="ad in item.answer_diffs || []" :key="'ca-' + item.exam_id + ad.unit_id" class="comm-diff-sub">
              <div class="small"><strong>[答案] {{ ad.summary }}</strong></div>
              <template v-if="ad.change_type === 'modified'">
                <div v-for="(fd, idx) in ad.fields" :key="idx" class="comm-diff-field-row">
                  <code class="small">{{ fd.path }}</code>
                  <div class="comm-diff-before">旧版：{{ fmtValue(fd.before) }}</div>
                  <div class="comm-diff-after">新版：{{ fmtValue(fd.after) }}</div>
                </div>
              </template>
            </div>
            <div v-for="md in item.media_diffs || []" :key="'cm-' + item.exam_id + md.media_type" class="comm-diff-sub">
              <div class="small"><strong>[媒体] {{ md.summary }}</strong></div>
              <div v-if="md.before" class="comm-diff-before">旧版：{{ md.before.filename }}（{{ fmtBytes(md.before.size) }}，{{ md.before.sha256 }}）</div>
              <div v-if="md.after" class="comm-diff-after">新版：{{ md.after.filename }}（{{ fmtBytes(md.after.size) }}，{{ md.after.sha256 }}）</div>
            </div>
          </div>
        </div>
        <div v-for="item in checkResult.deleted" :key="'d-' + item.exam_id" class="comm-diff-item">
          <span class="comm-badge red">下架</span> <strong>{{ item.title }}</strong><span v-if="item.local_modified" class="muted small">（将保留您的本地修改）</span>
        </div>
      </div>
    </div>

    <div v-if="(pullResult?.updated_details?.length || status?.last_pull_summary?.updated_details?.length)" class="comm-card">
      <div>
        <h2>最近一次拉取变动明细（{{ pullResult?.release_version || status?.last_pull_summary?.release_version || '官方更新' }}）</h2>
        <p class="muted small">同步时间：{{ formatTime(pullResult?.synced_at || status?.last_pull_summary?.synced_at) }}</p>
      </div>
      <div class="comm-list" style="margin-top:10px">
        <div v-for="ud in (pullResult?.updated_details || status?.last_pull_summary?.updated_details || [])" :key="'ud-' + ud.exam_id" class="comm-diff-item">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
            <div>
              <span class="comm-badge" :class="ud.outcome === 'conflict' ? 'red' : 'green'">{{ ud.outcome === 'conflict' ? '存在冲突' : ud.outcome === 'auto_merged' ? '自动合并' : ud.outcome === 'auto_absorbed' ? '已吸收' : '已更新' }}</span>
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

    <div class="comm-card">
      <h2>同步冲突处理（{{ conflicts.length }}）</h2>
      <p v-if="!conflicts.length" class="muted small" style="margin-top:6px">当前没有需要手动决策的版本冲突。</p>
      <div v-else class="comm-list" style="margin-top:10px">
        <div v-for="c in conflicts" :key="c.exam_id" class="comm-diff-item" style="display:flex;justify-content:space-between;align-items:center;gap:12px">
          <div>
            <span class="comm-badge red">存在冲突</span> <strong>{{ c.title }}</strong>
            <span class="muted small"> · 本地基准 {{ c.base_version || `v${c.base_revision}` }} vs 官方新版 {{ c.official_version || `v${c.official_revision}` }}</span>
            <span v-if="c.conflict_part_labels.length" class="muted small"> · 冲突正文：{{ c.conflict_part_labels.join('、') }}</span>
            <span v-if="c.conflict_answer_labels?.length" class="muted small"> · 冲突答案：{{ c.conflict_answer_labels.join('、') }}</span>
          </div>
          <button class="primary-button" @click="inspectConflict(c.exam_id)">查看对比与决策</button>
        </div>
      </div>

      <div v-if="activeConflict" style="margin-top:16px;border-top:1px solid var(--line);padding-top:14px">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px">
          <h3>冲突详情：{{ activeConflict.title }}（{{ activeConflict.base_version || `v${activeConflict.base_revision}` }} → {{ activeConflict.official_version || `v${activeConflict.official_revision}` }}）</h3>
          <div class="community-actions">
            <button class="secondary-button" :disabled="busy" @click="resolve(activeConflict.exam_id, 'use_official')">采用官方新版</button>
            <button class="secondary-button" :disabled="busy" @click="resolve(activeConflict.exam_id, 'keep_local')">保留本地版本</button>
            <button class="primary-button" :disabled="busy" @click="resolve(activeConflict.exam_id, 'manual_merge')">保存手动合并结果</button>
          </div>
        </div>
        <div v-for="cmp in activeConflict.comparisons" :key="cmp.part" class="comm-diff-item" style="margin-top:12px">
          <strong>冲突正文板块：{{ cmp.label }}（{{ cmp.part }}）</strong>
          <div class="comm-grid-2" style="margin-top:8px">
            <div><div class="small muted">官方新版（{{ activeConflict.official_version || `v${activeConflict.official_revision}` }}）</div><pre class="comm-diff-after comm-code">{{ fmtValue(cmp.official_value) }}</pre></div>
            <div><div class="small muted">您的本地修改</div><pre class="comm-diff-before comm-code">{{ fmtValue(cmp.local_value) }}</pre></div>
          </div>
          <div class="comm-form-row" style="margin-top:10px">
            <label>手动合并 JSON（点击“保存手动合并结果”生效）</label>
            <textarea v-model="manualJson[cmp.part]" class="comm-textarea comm-code" rows="6"></textarea>
          </div>
        </div>
        <div v-for="cmp in activeConflict.answer_comparisons || []" :key="'ans-' + cmp.unit_id" class="comm-diff-item" style="margin-top:12px">
          <strong>冲突答案单元：{{ cmp.label }}（{{ cmp.unit_id }}）</strong>
          <div v-if="cmp.fields.length" class="comm-diff-detail-list" style="margin-top:8px">
            <div v-for="(fd, idx) in cmp.fields.slice(0, 12)" :key="idx" class="comm-diff-field-row">
              <code class="small">{{ fd.path }}</code>
              <div class="comm-diff-after">官方新版：{{ fmtValue(fd.before) }}</div>
              <div class="comm-diff-before">您的本地答案：{{ fmtValue(fd.after) }}</div>
            </div>
          </div>
          <div class="comm-grid-2" style="margin-top:8px">
            <div><div class="small muted">官方新版答案（{{ activeConflict.official_version || `v${activeConflict.official_revision}` }}）</div><pre class="comm-diff-after comm-code">{{ fmtValue(cmp.official_value) }}</pre></div>
            <div><div class="small muted">您的本地答案</div><pre class="comm-diff-before comm-code">{{ fmtValue(cmp.local_value) }}</pre></div>
          </div>
          <div class="comm-form-row" style="margin-top:10px">
            <label>手动合并答案 JSON（点击“保存手动合并结果”生效）</label>
            <textarea v-model="manualAnswerJson[cmp.unit_id]" class="comm-textarea comm-code" rows="6"></textarea>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.sync-diff-legend {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 14px;
  margin-bottom: 8px;
  font-size: 12px;
  color: var(--muted);
}
.sync-diff-legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.sync-diff-dot {
  width: 11px;
  height: 11px;
  border-radius: 3px;
  border: 1px solid transparent;
  display: inline-block;
}
.sync-diff-dot.is-added {
  background: #eff6ff;
  border-color: #93c5fd;
}
.sync-diff-dot.is-modified {
  background: #fefce8;
  border-color: #fcd34d;
}
.sync-diff-dot.is-removed {
  background: #fef2f2;
  border-color: #fca5a5;
}
.sync-compare-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.sync-diff-col {
  border: 1px solid var(--line);
  border-radius: 10px;
  background: #fff;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}
.sync-diff-col-head {
  padding: 9px 14px;
  font-size: 13px;
  font-weight: 600;
  border-bottom: 1px solid var(--line);
  flex-shrink: 0;
}
.sync-diff-col-head.is-before {
  background: #fdf2f2;
  color: #8b2020;
}
.sync-diff-col-head.is-after {
  background: #eef6f0;
  color: #1f5c43;
}
.sync-diff-col-scroll {
  max-height: 68vh;
  overflow: auto;
  padding: 16px 20px;
  font-size: 15px;
  line-height: 1.7;
}
@media (max-width: 900px) {
  .sync-compare-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>

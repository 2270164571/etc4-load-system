<script setup lang="ts">
import { computed, onActivated, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import Icon from '../../../components/Icon.vue'
import {
  fetchMySystemFeedback,
  fetchPublicChangelog,
  fetchPublicRoadmap,
  fetchSystemFeedbackTaxonomy,
  retryMySystemFeedback,
  submitSystemBug,
  submitSystemSuggestion,
  syncSystemFeedbackNow,
  type MySystemFeedbackItem,
  type PublicChangelogItem,
  type PublicRoadmapItem,
  type SystemFeedbackTaxonomy,
} from '../../../api/modules/systemFeedback'
import './styles/community.css'
import './styles/system-feedback.css'

type ModuleTab = 'bug' | 'improvement'
type BugSubView = 'history' | 'submit' | 'mine'
type ImpSubView = 'history' | 'roadmap' | 'submit' | 'mine'

const route = useRoute()
const activeModule = ref<ModuleTab>('bug')
const bugSubView = ref<BugSubView>('history')
const impSubView = ref<ImpSubView>('history')

const taxonomy = ref<SystemFeedbackTaxonomy | null>(null)
const busy = ref(false)
const syncing = ref(false)
const banner = ref<{ kind: 'ok' | 'err'; text: string } | null>(null)
const lightboxUrl = ref<string | null>(null)

function showBanner(kind: 'ok' | 'err', text: string) {
  banner.value = { kind, text }
  window.setTimeout(() => {
    if (banner.value?.text === text) banner.value = null
  }, 4500)
}

function formatTime(iso?: string | null): string {
  if (!iso) return '—'
  return iso.replace('T', ' ').replace('Z', '').slice(0, 16)
}

function statusBadgeClass(status: string): string {
  if (status === 'fixed' || status === 'shipped' || status === 'published') return 'green'
  if (status === 'pending' || status === 'evaluating' || status === 'queued') return 'amber'
  if (status === 'confirmed' || status === 'planned' || status === 'in_progress' || status === 'upcoming') return 'blue'
  return 'neutral'
}

// --- Roadmap (Improvement Module) ---
const rmFilters = reactive({ module: 'all', status: 'all' })
const allRoadmapItems = ref<PublicRoadmapItem[]>([])
const roadmapHasSynced = ref(false)
const roadmapUpdatedAt = ref<string | null>(null)
const roadmapItems = computed(() =>
  allRoadmapItems.value.filter((item) => {
    if (rmFilters.module !== 'all' && item.module !== rmFilters.module) return false
    if (rmFilters.status !== 'all' && item.status !== rmFilters.status) return false
    return true
  }),
)

// --- Changelog (Split by Bug Fix vs Improvement) ---
const bugClFilters = reactive({ module: 'all', q: '' })
const impClFilters = reactive({ module: 'all', q: '' })
const allChangelogItems = ref<PublicChangelogItem[]>([])
const changelogHasSynced = ref(false)

function groupByVersion(items: PublicChangelogItem[]) {
  const map = new Map<string, { version: string; release_date: string; items: PublicChangelogItem[] }>()
  for (const item of items) {
    const key = item.version || '历史版本'
    if (!map.has(key)) {
      map.set(key, { version: key, release_date: item.release_date || '', items: [] })
    }
    map.get(key)!.items.push(item)
  }
  return Array.from(map.values())
}

function filterChangelog(changeType: 'bug_fix' | 'improvement', module: string, q: string) {
  const kw = q.trim().toLowerCase()
  return allChangelogItems.value.filter((item) => {
    if (item.change_type !== changeType) return false
    if (module !== 'all' && item.module !== module) return false
    if (kw) {
      const hay = `${item.version} ${item.title} ${item.description} ${item.source_ids.join(' ')}`.toLowerCase()
      if (!hay.includes(kw)) return false
    }
    return true
  })
}

const bugChangelogAllCount = computed(() => allChangelogItems.value.filter((i) => i.change_type === 'bug_fix').length)
const impChangelogAllCount = computed(() => allChangelogItems.value.filter((i) => i.change_type === 'improvement').length)

const groupedBugChangelog = computed(() =>
  groupByVersion(filterChangelog('bug_fix', bugClFilters.module, bugClFilters.q)),
)
const groupedImpChangelog = computed(() =>
  groupByVersion(filterChangelog('improvement', impClFilters.module, impClFilters.q)),
)

// --- My Feedback (Split by Bug vs Suggestion, Master-Detail) ---
const allMyItems = ref<MySystemFeedbackItem[]>([])
const myBugStatusFilter = ref<'all' | 'pending' | 'confirmed' | 'fixed' | 'closed'>('all')
const mySugStatusFilter = ref<'all' | 'pending' | 'planned' | 'in_progress' | 'shipped' | 'declined'>('all')
const selectedBugMineId = ref<string>('')
const selectedSugMineId = ref<string>('')

const myBugItems = computed(() => allMyItems.value.filter((i) => i.kind === 'bug'))
const mySugItems = computed(() => allMyItems.value.filter((i) => i.kind === 'suggestion'))
const myBugQueuedCount = computed(() => myBugItems.value.filter((i) => i.delivery_status === 'queued').length)
const mySugQueuedCount = computed(() => mySugItems.value.filter((i) => i.delivery_status === 'queued').length)

const filteredMyBugItems = computed(() =>
  myBugItems.value.filter((i) => myBugStatusFilter.value === 'all' || i.status === myBugStatusFilter.value),
)
const filteredMySugItems = computed(() =>
  mySugItems.value.filter((i) => mySugStatusFilter.value === 'all' || i.status === mySugStatusFilter.value),
)

const selectedBugMine = computed(
  () => filteredMyBugItems.value.find((i) => i.id === selectedBugMineId.value) ?? filteredMyBugItems.value[0] ?? null,
)
const selectedSugMine = computed(
  () => filteredMySugItems.value.find((i) => i.id === selectedSugMineId.value) ?? filteredMySugItems.value[0] ?? null,
)

watch(
  filteredMyBugItems,
  (list) => {
    if (!list.length) selectedBugMineId.value = ''
    else if (!list.some((i) => i.id === selectedBugMineId.value)) selectedBugMineId.value = list[0].id
  },
  { immediate: true },
)

watch(
  filteredMySugItems,
  (list) => {
    if (!list.length) selectedSugMineId.value = ''
    else if (!list.some((i) => i.id === selectedSugMineId.value)) selectedSugMineId.value = list[0].id
  },
  { immediate: true },
)

function onMineListKeydown(e: KeyboardEvent, kind: 'bug' | 'suggestion') {
  const list = kind === 'bug' ? filteredMyBugItems.value : filteredMySugItems.value
  if (!list.length || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return
  e.preventDefault()
  const currentId = kind === 'bug' ? selectedBugMine.value?.id : selectedSugMine.value?.id
  const idx = list.findIndex((i) => i.id === currentId)
  const nextIdx =
    idx < 0 ? 0 : e.key === 'ArrowDown' ? Math.min(idx + 1, list.length - 1) : Math.max(idx - 1, 0)
  if (kind === 'bug') selectedBugMineId.value = list[nextIdx].id
  else selectedSugMineId.value = list[nextIdx].id
}

// --- Bug Form ---
interface SelectedFile {
  file: File
  previewUrl: string
}

const bugForm = reactive({
  module: 'library',
  severity: 'major',
  title: '',
  description: '',
  expected_result: '',
  include_env: true,
})
const bugFiles = ref<SelectedFile[]>([])

const envSnapshot = computed(() => ({
  app_version: taxonomy.value?.env_defaults.app_version || '2.0.0',
  official_release_version: taxonomy.value?.env_defaults.official_release_version || '未同步',
  os: taxonomy.value?.env_defaults.os || navigator.platform || 'Unknown',
  browser: navigator.userAgent.slice(0, 120),
  viewport: `${window.innerWidth}x${window.innerHeight}`,
  route: route.fullPath,
}))

// --- Suggestion Form ---
const sugForm = reactive({
  module: 'library',
  category: 'feature',
  priority: 'medium',
  title: '',
  pain_point: '',
  proposal: '',
})
const sugFiles = ref<SelectedFile[]>([])

const matchedRoadmapHints = computed(() => {
  const q = sugForm.title.trim().toLowerCase()
  if (q.length < 2) return []
  const tokens = q.split(/\s+/).filter((t) => t.length >= 2)
  return allRoadmapItems.value
    .filter((r) => {
      const hay = `${r.title} ${r.description}`.toLowerCase()
      return hay.includes(q) || tokens.some((tk) => hay.includes(tk))
    })
    .slice(0, 3)
})

const moduleRoadmapPreview = computed(() => {
  return allRoadmapItems.value.filter((r) => r.module === sugForm.module).slice(0, 4)
})

// --- File Helpers ---
function getFileList(which: 'bug' | 'suggestion') {
  return which === 'bug' ? bugFiles : sugFiles
}

function addImages(which: 'bug' | 'suggestion', incoming: FileList | File[], maxCount: number) {
  const target = getFileList(which)
  const allowed = ['image/png', 'image/jpeg', 'image/webp']
  for (const f of Array.from(incoming)) {
    if (target.value.length >= maxCount) {
      showBanner('err', `最多上传 ${maxCount} 张图片（PNG/JPG/WEBP，单张 ≤ 5MB）`)
      break
    }
    if (!allowed.includes(f.type) && !/\.(png|jpe?g|webp)$/i.test(f.name)) {
      showBanner('err', `不支持的文件格式：${f.name}，仅支持 PNG/JPG/WEBP`)
      continue
    }
    if (f.size > 5 * 1024 * 1024) {
      showBanner('err', `图片 ${f.name} 超过 5MB 大小限制`)
      continue
    }
    target.value.push({ file: f, previewUrl: URL.createObjectURL(f) })
  }
}

function removeImage(which: 'bug' | 'suggestion', idx: number) {
  const target = getFileList(which)
  const [removed] = target.value.splice(idx, 1)
  if (removed) URL.revokeObjectURL(removed.previewUrl)
}

function clearImages(which: 'bug' | 'suggestion') {
  const target = getFileList(which)
  for (const item of target.value) URL.revokeObjectURL(item.previewUrl)
  target.value = []
}

function handlePasteImages(event: ClipboardEvent, which: 'bug' | 'suggestion', maxCount: number) {
  const items = event.clipboardData?.items
  if (!items) return
  const imgs: File[] = []
  for (const item of Array.from(items)) {
    if (item.type.startsWith('image/')) {
      const f = item.getAsFile()
      if (f) imgs.push(f)
    }
  }
  if (imgs.length) addImages(which, imgs, maxCount)
}

function onWindowKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && lightboxUrl.value) {
    lightboxUrl.value = null
  }
}

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onWindowKeydown)
  clearImages('bug')
  clearImages('suggestion')
})

// --- Data Loading ---
async function loadRoadmap() {
  const res = await fetchPublicRoadmap()
  allRoadmapItems.value = res.items
  roadmapHasSynced.value = res.has_synced
  roadmapUpdatedAt.value = res.updated_at
}

async function loadChangelog() {
  const res = await fetchPublicChangelog({ change_type: 'all', module: 'all', q: '' })
  allChangelogItems.value = res.items
  changelogHasSynced.value = res.has_synced
}

async function loadMine() {
  const res = await fetchMySystemFeedback({ kind: 'all', status: 'all' })
  allMyItems.value = res.items
}

async function refreshAll() {
  await Promise.all([loadRoadmap(), loadChangelog(), loadMine()])
}

async function handleSyncNow() {
  syncing.value = true
  try {
    const res = await syncSystemFeedbackNow()
    await refreshAll()
    const parts: string[] = []
    if (res.synced_domains.length) parts.push(`已更新 ${res.synced_domains.length} 项官方快照`)
    if (res.retried_queued > 0) parts.push(`已补发 ${res.retried_queued} 条离线暂存反馈`)
    showBanner('ok', parts.length ? `同步完成：${parts.join('，')}。` : '同步完成，当前已是最新状态。')
  } catch (err) {
    showBanner('err', err instanceof Error ? err.message : '同步失败，请检查同步源配置')
  } finally {
    syncing.value = false
  }
}

function applyRouteQuery() {
  const qTab = String(route.query.tab || '')
  if (qTab === 'bug') {
    activeModule.value = 'bug'
    bugSubView.value = 'submit'
  } else if (qTab === 'suggestion') {
    activeModule.value = 'improvement'
    impSubView.value = 'submit'
  } else if (qTab === 'roadmap') {
    activeModule.value = 'improvement'
    impSubView.value = 'roadmap'
  } else if (qTab === 'changelog') {
    activeModule.value = 'bug'
    bugSubView.value = 'history'
  } else if (qTab === 'mine') {
    bugSubView.value = 'mine'
    impSubView.value = 'mine'
  }
  if (typeof route.query.module === 'string' && route.query.module) {
    bugForm.module = route.query.module
    sugForm.module = route.query.module
  }
  if (typeof route.query.title === 'string' && route.query.title) {
    bugForm.title = route.query.title
  }
  if (typeof route.query.error === 'string' && route.query.error) {
    bugForm.description = `触发异常信息：\n${route.query.error}\n\n复现步骤：\n1. `
  }
}

watch(() => route.query, applyRouteQuery)

onMounted(async () => {
  window.addEventListener('keydown', onWindowKeydown)
  applyRouteQuery()
  try {
    taxonomy.value = await fetchSystemFeedbackTaxonomy()
    await refreshAll()
  } catch (err) {
    showBanner('err', err instanceof Error ? err.message : '加载系统反馈中心失败')
  }
})

onActivated(() => {
  applyRouteQuery()
  refreshAll().catch(() => {})
})

// --- Submit Actions ---
async function handleSubmitBug() {
  if (bugForm.title.trim().length < 5) {
    showBanner('err', '请填写 5-80 字的 Bug 标题')
    return
  }
  if (bugForm.description.trim().length < 10) {
    showBanner('err', '请至少输入 10 字描述问题与复现步骤')
    return
  }
  busy.value = true
  try {
    const created = await submitSystemBug({
      module: bugForm.module,
      severity: bugForm.severity,
      title: bugForm.title,
      description: bugForm.description,
      expected_result: bugForm.expected_result,
      include_env: bugForm.include_env,
      env_snapshot: bugForm.include_env ? envSnapshot.value : null,
      files: bugFiles.value.map((x) => x.file),
    })
    bugForm.title = ''
    bugForm.description = ''
    bugForm.expected_result = ''
    clearImages('bug')
    await loadMine()
    bugSubView.value = 'mine'
    selectedBugMineId.value = created.id
    showBanner(
      'ok',
      created.delivery_status === 'delivered'
        ? `系统 Bug 报告已提交（${created.id}），可在「我的反馈」追踪修复进度。`
        : '当前处于离线状态，报告已暂存本地，恢复同步后将自动发送。',
    )
  } catch (err) {
    showBanner('err', err instanceof Error ? err.message : '提交失败')
  } finally {
    busy.value = false
  }
}

async function handleSubmitSuggestion() {
  if (sugForm.title.trim().length < 5) {
    showBanner('err', '请填写 5-80 字的建议标题')
    return
  }
  if (sugForm.pain_point.trim().length < 10) {
    showBanner('err', '请至少输入 10 字描述您的使用场景或当前痛点')
    return
  }
  busy.value = true
  try {
    const created = await submitSystemSuggestion({
      module: sugForm.module,
      category: sugForm.category,
      priority: sugForm.priority,
      title: sugForm.title,
      pain_point: sugForm.pain_point,
      proposal: sugForm.proposal,
      files: sugFiles.value.map((x) => x.file),
    })
    sugForm.title = ''
    sugForm.pain_point = ''
    sugForm.proposal = ''
    clearImages('suggestion')
    await loadMine()
    impSubView.value = 'mine'
    selectedSugMineId.value = created.id
    showBanner(
      'ok',
      created.delivery_status === 'delivered'
        ? `改进建议已提交（${created.id}），感谢帮助系统变得更好！`
        : '当前处于离线状态，改进建议已暂存本地，恢复同步后将自动发送。',
    )
  } catch (err) {
    showBanner('err', err instanceof Error ? err.message : '提交失败')
  } finally {
    busy.value = false
  }
}

async function handleRetryMine(itemId: string) {
  busy.value = true
  try {
    await retryMySystemFeedback(itemId)
    await loadMine()
    showBanner('ok', '重传成功，工单已送达收件箱。')
  } catch (err) {
    showBanner('err', err instanceof Error ? err.message : '重传失败，请检查同步通道')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section
    class="community-page"
    :class="{ 'fb-page': (activeModule === 'bug' && bugSubView === 'mine') || (activeModule === 'improvement' && impSubView === 'mine') }"
  >
    <!-- Header -->
    <header class="community-header">
      <div>
        <h1>系统反馈与更新中心</h1>
        <p>分为「Bug 模块」与「改进模块」：默认展示历史记录，支持提交反馈、查看我的反馈及即将改进计划。</p>
      </div>
      <div class="community-actions">
        <div class="usf-header-stats">
          <span class="usf-stat-chip">
            Bug 修复 <strong>{{ bugChangelogAllCount }}</strong>
          </span>
          <span class="usf-stat-chip">
            即将改进 <strong>{{ allRoadmapItems.length }}</strong>
          </span>
          <span class="usf-stat-chip">
            我的反馈 <strong>{{ allMyItems.length }}</strong>
          </span>
        </div>
        <button class="secondary-button" type="button" :disabled="syncing" @click="handleSyncNow">
          <Icon name="sync" />
          <span>{{ syncing ? '同步中...' : '同步最新计划与状态' }}</span>
        </button>
      </div>
    </header>

    <!-- Banner -->
    <div v-if="banner" class="usf-banner" :class="banner.kind" role="status">
      <span>{{ banner.text }}</span>
      <button class="usf-banner-close" type="button" @click="banner = null">关闭</button>
    </div>

    <!-- Top-Level 2 Modules -->
    <nav class="community-tabs" role="tablist" aria-label="系统反馈模块">
      <button
        class="community-tab"
        :class="{ active: activeModule === 'bug' }"
        type="button"
        role="tab"
        :aria-selected="activeModule === 'bug'"
        @click="activeModule = 'bug'"
      >
        <span>Bug 模块</span>
        <span v-if="myBugQueuedCount" class="usf-tab-count warn">{{ myBugQueuedCount }} 待同步</span>
        <span v-else class="usf-tab-count">{{ bugChangelogAllCount }}</span>
      </button>
      <button
        class="community-tab"
        :class="{ active: activeModule === 'improvement' }"
        type="button"
        role="tab"
        :aria-selected="activeModule === 'improvement'"
        @click="activeModule = 'improvement'"
      >
        <span>改进模块</span>
        <span v-if="mySugQueuedCount" class="usf-tab-count warn">{{ mySugQueuedCount }} 待同步</span>
        <span v-else class="usf-tab-count">{{ impChangelogAllCount + allRoadmapItems.length }}</span>
      </button>
    </nav>

    <!-- ==================== MODULE 1: BUG 模块 ==================== -->
    <template v-if="activeModule === 'bug'">
      <div class="comm-card usf-toolbar">
        <div class="usf-subnav" role="tablist" aria-label="Bug 模块功能切换">
          <button
            type="button"
            role="tab"
            :aria-selected="bugSubView === 'history'"
            class="usf-subnav-btn"
            :class="{ active: bugSubView === 'history' }"
            @click="bugSubView = 'history'"
          >
            <span>历史记录</span>
            <span class="usf-subnav-count">{{ bugChangelogAllCount }}</span>
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="bugSubView === 'submit'"
            class="usf-subnav-btn"
            :class="{ active: bugSubView === 'submit' }"
            @click="bugSubView = 'submit'"
          >
            <Icon name="alert" />
            <span>提交 Bug</span>
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="bugSubView === 'mine'"
            class="usf-subnav-btn"
            :class="{ active: bugSubView === 'mine' }"
            @click="bugSubView = 'mine'"
          >
            <span>我的反馈</span>
            <span v-if="myBugQueuedCount" class="usf-subnav-count warn">{{ myBugQueuedCount }} 待同步</span>
            <span v-else-if="myBugItems.length" class="usf-subnav-count">{{ myBugItems.length }}</span>
          </button>
        </div>

        <div v-if="bugSubView === 'history'" class="usf-filters">
          <select v-model="bugClFilters.module" class="comm-select" aria-label="筛选模块">
            <option value="all">全部模块</option>
            <option v-for="(label, key) in taxonomy?.modules" :key="key" :value="key">{{ label }}</option>
          </select>
          <input
            v-model="bugClFilters.q"
            class="comm-input"
            placeholder="搜索版本号、关键词或单号..."
            aria-label="搜索 Bug 修复历史"
          />
        </div>
      </div>

      <!-- Bug Subview 1: 历史记录（默认） -->
      <template v-if="bugSubView === 'history'">
        <div v-if="!groupedBugChangelog.length" class="comm-card usf-empty">
          <p v-if="!changelogHasSynced">暂无已同步的 Bug 修复历史，请点击同步获取官方更新日志。</p>
          <p v-else>当前筛选条件下暂无 Bug 修复记录。</p>
          <div class="usf-empty-actions">
            <button v-if="!changelogHasSynced" class="primary-button" type="button" :disabled="syncing" @click="handleSyncNow">
              <Icon name="sync" />
              <span>立即同步</span>
            </button>
            <button
              v-else-if="bugClFilters.module !== 'all' || bugClFilters.q"
              class="secondary-button"
              type="button"
              @click="bugClFilters.module = 'all'; bugClFilters.q = ''"
            >
              清空筛选条件
            </button>
            <button class="primary-button" type="button" @click="bugSubView = 'submit'">提交 Bug</button>
          </div>
        </div>

        <div v-else class="usf-stack">
          <section v-for="group in groupedBugChangelog" :key="group.version" class="comm-card usf-version-card">
            <div class="usf-version-head">
              <div class="usf-meta-row">
                <span class="usf-version-num">{{ group.version }}</span>
                <span>{{ group.release_date }}</span>
              </div>
              <span class="usf-meta-row">共 {{ group.items.length }} 项修复</span>
            </div>
            <div
              v-for="entry in group.items"
              :key="entry.id"
              class="usf-cl-item"
              :class="{ 'is-mine': entry.related_to_me }"
            >
              <div class="usf-meta-row">
                <span class="comm-badge red">{{ entry.change_type_label }}</span>
                <span class="comm-badge neutral">{{ entry.module_label }}</span>
                <span v-if="entry.related_to_me" class="comm-badge mine">与我相关</span>
                <span v-if="entry.source_ids.length">关联编号：{{ entry.source_ids.join(', ') }}</span>
              </div>
              <div class="usf-cl-title">{{ entry.title }}</div>
              <p v-if="entry.description" class="usf-card-desc">{{ entry.description }}</p>
            </div>
          </section>
        </div>
      </template>

      <!-- Bug Subview 2: 提交 Bug -->
      <template v-else-if="bugSubView === 'submit'">
        <div class="usf-form-layout" @paste="(e) => handlePasteImages(e, 'bug', 4)">
          <form class="comm-card" @submit.prevent="handleSubmitBug">
            <div class="usf-form-grid">
              <div class="comm-form-row">
                <label>所属系统模块 <span class="usf-req">*</span></label>
                <select v-model="bugForm.module" class="comm-select">
                  <option v-for="(label, key) in taxonomy?.modules" :key="key" :value="key">{{ label }}</option>
                </select>
              </div>
              <div class="comm-form-row">
                <label>严重程度 <span class="usf-req">*</span></label>
                <div class="usf-choice-row" role="radiogroup" aria-label="严重程度">
                  <button
                    v-for="(label, key) in taxonomy?.bug_severities"
                    :key="key"
                    type="button"
                    role="radio"
                    :aria-checked="bugForm.severity === key"
                    class="usf-choice"
                    :class="{ active: bugForm.severity === key }"
                    @click="bugForm.severity = String(key)"
                  >
                    {{ label }}
                  </button>
                </div>
              </div>
            </div>

            <div class="comm-form-row">
              <label>Bug 标题（5-80 字）<span class="usf-req">*</span></label>
              <input
                v-model="bugForm.title"
                class="comm-input"
                maxlength="80"
                placeholder="例如：导出六级试卷为 Word 时进度条卡在 90% 无响应"
              />
            </div>

            <div class="comm-form-row">
              <label>问题描述与复现步骤（至少 10 字）<span class="usf-req">*</span></label>
              <textarea
                v-model="bugForm.description"
                class="comm-textarea"
                maxlength="2000"
                placeholder="请描述触发条件、操作步骤与实际现象（支持直接 Ctrl+V 粘贴截图）..."
              />
            </div>

            <div class="comm-form-row">
              <label>期望结果（选填）</label>
              <input
                v-model="bugForm.expected_result"
                class="comm-input"
                maxlength="500"
                placeholder="例如：点击导出后应在数秒内生成 Word 并允许下载"
              />
            </div>

            <div class="comm-form-row">
              <label>错误截图（选填，最多 4 张，支持 Ctrl+V 粘贴）</label>
              <div class="usf-upload-box">
                <div class="usf-row-between">
                  <span class="usf-meta-row">仅支持 PNG / JPG / WEBP，单张不超过 5MB（已选 {{ bugFiles.length }}/4）</span>
                  <label class="secondary-button usf-file-btn">
                    <Icon name="upload" />
                    <span>选择图片</span>
                    <input
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      multiple
                      class="usf-file-input"
                      @change="(e) => { const inp = e.target as HTMLInputElement; if (inp.files) addImages('bug', inp.files, 4); inp.value = '' }"
                    />
                  </label>
                </div>
                <div v-if="bugFiles.length" class="usf-thumbs">
                  <div v-for="(item, idx) in bugFiles" :key="item.previewUrl" class="usf-thumb-wrap">
                    <img :src="item.previewUrl" :alt="item.file.name" class="usf-thumb" @click="lightboxUrl = item.previewUrl" />
                    <button type="button" class="usf-thumb-del" aria-label="移除图片" @click="removeImage('bug', idx)">×</button>
                  </div>
                </div>
              </div>
            </div>

            <div class="usf-form-submit">
              <button class="primary-button" type="submit" :disabled="busy">
                <Icon name="check" />
                <span>{{ busy ? '提交中...' : '提交系统 Bug 报告' }}</span>
              </button>
            </div>
          </form>

          <aside class="comm-card">
            <h3 class="usf-sidebar-title">脱敏环境信息与隐私说明</h3>
            <label class="usf-env-check">
              <input v-model="bugForm.include_env" type="checkbox" />
              <span>附带脱敏运行环境快照（帮助更快定位问题）</span>
            </label>
            <div v-if="bugForm.include_env">
              <span class="usf-meta-row">提交前预览（严禁包含本机绝对路径或 API Key）：</span>
              <pre class="usf-env-pre">{{ JSON.stringify(envSnapshot, null, 2) }}</pre>
            </div>
            <p class="usf-card-desc">
              若是<strong>单套四六级试卷正文、答案、PDF 或听力音频</strong>内容有误，请前往顶部「报错纠错」页面提交，可自动关联具体试卷与题号。
            </p>
          </aside>
        </div>
      </template>

      <!-- Bug Subview 3: 我的反馈（主从详情布局） -->
      <template v-else>
        <div class="fb-split">
          <!-- 左侧：我的 Bug 列表 -->
          <div class="comm-card fb-pane">
            <div class="fb-pane-head">
              <h2>我的 Bug 报告（{{ myBugItems.length }}）</h2>
              <div class="fb-filter-pills" role="group" aria-label="按状态筛选 Bug 反馈">
                <button
                  type="button"
                  class="fb-filter-pill"
                  :class="{ active: myBugStatusFilter === 'all' }"
                  @click="myBugStatusFilter = 'all'"
                >
                  全部 {{ myBugItems.length }}
                </button>
                <button
                  type="button"
                  class="fb-filter-pill"
                  :class="{ active: myBugStatusFilter === 'pending' }"
                  @click="myBugStatusFilter = 'pending'"
                >
                  待排查
                </button>
                <button
                  type="button"
                  class="fb-filter-pill"
                  :class="{ active: myBugStatusFilter === 'confirmed' }"
                  @click="myBugStatusFilter = 'confirmed'"
                >
                  已确认
                </button>
                <button
                  type="button"
                  class="fb-filter-pill"
                  :class="{ active: myBugStatusFilter === 'fixed' }"
                  @click="myBugStatusFilter = 'fixed'"
                >
                  已修复
                </button>
              </div>
            </div>

            <div v-if="!myBugItems.length" class="usf-empty">
              <p>你还没有提交过系统 Bug 报告。</p>
              <button class="primary-button" type="button" @click="bugSubView = 'submit'">提交 Bug</button>
            </div>
            <div v-else-if="!filteredMyBugItems.length" class="usf-empty">
              <p>当前筛选条件下暂无 Bug 记录。</p>
              <button class="secondary-button" type="button" @click="myBugStatusFilter = 'all'">查看全部</button>
            </div>
            <div
              v-else
              class="fb-list-scroll"
              role="listbox"
              aria-label="我的系统 Bug 列表"
              @keydown="(e) => onMineListKeydown(e, 'bug')"
            >
              <button
                v-for="item in filteredMyBugItems"
                :key="item.id"
                type="button"
                role="option"
                :aria-selected="selectedBugMine?.id === item.id"
                class="fb-list-item"
                :class="{ 'is-selected': selectedBugMine?.id === item.id }"
                @click="selectedBugMineId = item.id"
              >
                <div class="fb-list-top">
                  <span class="fb-list-title">{{ item.title }}</span>
                  <span class="comm-badge" :class="statusBadgeClass(item.status)" style="flex-shrink: 0">
                    {{ item.status_label }}
                  </span>
                </div>
                <div class="fb-list-sub">
                  <span class="comm-badge neutral">{{ item.module_label }}</span>
                  <span v-if="item.severity_label" class="comm-badge red">{{ item.severity_label }}</span>
                  <span v-if="item.delivery_status === 'queued'" class="comm-badge amber">待同步</span>
                  <span v-if="item.fixed_version" class="comm-badge green">修复于 {{ item.fixed_version }}</span>
                </div>
                <div v-if="item.description" class="fb-list-snippet">{{ item.description }}</div>
                <div class="fb-list-meta">
                  <span>{{ item.id }}</span>
                  <span>{{ formatTime(item.created_at) }}</span>
                </div>
              </button>
            </div>
          </div>

          <!-- 右侧：Bug 详细信息 -->
          <aside class="comm-card fb-pane" aria-label="系统 Bug 详细信息">
            <div v-if="selectedBugMine" class="fb-detail-scroll">
              <div class="fb-detail-head">
                <div>
                  <div class="fb-detail-badges">
                    <span class="comm-badge neutral">{{ selectedBugMine.module_label }}</span>
                    <span v-if="selectedBugMine.severity_label" class="comm-badge red">
                      {{ selectedBugMine.severity_label }}
                    </span>
                    <span class="comm-badge" :class="statusBadgeClass(selectedBugMine.status)">
                      {{ selectedBugMine.status_label }}
                    </span>
                    <span v-if="selectedBugMine.delivery_status === 'queued'" class="comm-badge amber">本地待同步</span>
                    <span class="small muted">{{ selectedBugMine.id }}</span>
                  </div>
                  <h2>{{ selectedBugMine.title }}</h2>
                  <div class="fb-detail-exam-sub">
                    提交于 {{ formatTime(selectedBugMine.created_at) }}
                    <template v-if="selectedBugMine.official_updated_at">
                      · 官方最近更新 {{ formatTime(selectedBugMine.official_updated_at) }}
                    </template>
                  </div>
                </div>
                <button
                  v-if="selectedBugMine.delivery_status === 'queued'"
                  class="primary-button"
                  type="button"
                  :disabled="busy"
                  @click="handleRetryMine(selectedBugMine.id)"
                >
                  立即重传
                </button>
              </div>

              <div class="fb-meta-grid">
                <div class="fb-meta-cell">
                  <span>所属系统模块</span>
                  <strong>{{ selectedBugMine.module_label }}</strong>
                </div>
                <div class="fb-meta-cell">
                  <span>严重程度</span>
                  <strong>{{ selectedBugMine.severity_label || '—' }}</strong>
                </div>
                <div class="fb-meta-cell">
                  <span>修复版本</span>
                  <strong>{{ selectedBugMine.fixed_version || '暂未发布修复版本' }}</strong>
                </div>
                <div class="fb-meta-cell">
                  <span>投递与同步状态</span>
                  <strong>
                    {{
                      selectedBugMine.delivery_status === 'queued'
                        ? '离线暂存（待同步发送）'
                        : selectedBugMine.official_updated_at
                          ? '已同步官方最新状态'
                          : '已投递审核队列'
                    }}
                  </strong>
                </div>
              </div>

              <div class="fb-detail-section">
                <div class="fb-detail-section-title">
                  <span>我提交的 Bug 详情</span>
                </div>

                <div v-if="selectedBugMine.description" class="fb-detail-field">
                  <span class="fb-detail-label">问题描述与复现步骤</span>
                  <div class="fb-detail-note">{{ selectedBugMine.description }}</div>
                </div>

                <div v-if="selectedBugMine.expected_result" class="fb-detail-field">
                  <span class="fb-detail-label">期望结果</span>
                  <div class="fb-quote-after">{{ selectedBugMine.expected_result }}</div>
                </div>

                <div v-if="selectedBugMine.attachments.length" class="fb-detail-field">
                  <span class="fb-detail-label">附带截图（点击查看大图）</span>
                  <div class="usf-thumbs">
                    <div v-for="att in selectedBugMine.attachments" :key="att.filename" class="fb-screenshot-wrap">
                      <img
                        :src="att.url"
                        :alt="att.original_filename"
                        class="fb-screenshot-thumb"
                        @click="lightboxUrl = att.url"
                      />
                    </div>
                  </div>
                </div>

                <details v-if="selectedBugMine.env_snapshot" class="fb-detail-field">
                  <summary class="fb-detail-label" style="cursor: pointer">脱敏运行环境快照（点击展开）</summary>
                  <pre class="usf-env-pre">{{ JSON.stringify(selectedBugMine.env_snapshot, null, 2) }}</pre>
                </details>
              </div>

              <div class="fb-detail-section is-resolution">
                <div class="fb-detail-section-title">
                  <span>官方处理进度与回复</span>
                  <span v-if="selectedBugMine.fixed_version" class="comm-badge green">
                    修复于 {{ selectedBugMine.fixed_version }}
                  </span>
                </div>
                <div v-if="selectedBugMine.admin_reply" class="fb-detail-note">
                  {{ selectedBugMine.admin_reply }}
                </div>
                <div v-else-if="selectedBugMine.delivery_status === 'queued'" class="fb-detail-note">
                  当前工单暂存在本地待同步队列{{ selectedBugMine.delivery_error ? `（${selectedBugMine.delivery_error}）` : '' }}，请点击右上角「立即重传」或连接同步源后自动发送。
                </div>
                <div v-else class="fb-detail-note muted">
                  工单已送达管理员队列，暂未填写回复说明；可点击页面右上角「同步最新计划与状态」获取最新进展。
                </div>
              </div>
            </div>

            <div v-else class="fb-empty-detail">
              <strong>暂无可展示的 Bug 详情</strong>
              <span class="small">请在左侧选择一条 Bug 报告查看详细内容，或点击上方「提交 Bug」新建报告。</span>
            </div>
          </aside>
        </div>
      </template>
    </template>

    <!-- ==================== MODULE 2: 改进模块 ==================== -->
    <template v-else>
      <div class="comm-card usf-toolbar">
        <div class="usf-subnav" role="tablist" aria-label="改进模块功能切换">
          <button
            type="button"
            role="tab"
            :aria-selected="impSubView === 'history'"
            class="usf-subnav-btn"
            :class="{ active: impSubView === 'history' }"
            @click="impSubView = 'history'"
          >
            <span>历史记录</span>
            <span class="usf-subnav-count">{{ impChangelogAllCount }}</span>
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="impSubView === 'roadmap'"
            class="usf-subnav-btn"
            :class="{ active: impSubView === 'roadmap' }"
            @click="impSubView = 'roadmap'"
          >
            <span>即将改进</span>
            <span class="usf-subnav-count">{{ allRoadmapItems.length }}</span>
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="impSubView === 'submit'"
            class="usf-subnav-btn"
            :class="{ active: impSubView === 'submit' }"
            @click="impSubView = 'submit'"
          >
            <Icon name="edit" />
            <span>提交建议</span>
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="impSubView === 'mine'"
            class="usf-subnav-btn"
            :class="{ active: impSubView === 'mine' }"
            @click="impSubView = 'mine'"
          >
            <span>我的反馈</span>
            <span v-if="mySugQueuedCount" class="usf-subnav-count warn">{{ mySugQueuedCount }} 待同步</span>
            <span v-else-if="mySugItems.length" class="usf-subnav-count">{{ mySugItems.length }}</span>
          </button>
        </div>

        <div v-if="impSubView === 'history'" class="usf-filters">
          <select v-model="impClFilters.module" class="comm-select" aria-label="筛选模块">
            <option value="all">全部模块</option>
            <option v-for="(label, key) in taxonomy?.suggestion_modules" :key="key" :value="key">{{ label }}</option>
          </select>
          <input
            v-model="impClFilters.q"
            class="comm-input"
            placeholder="搜索版本号、关键词或单号..."
            aria-label="搜索模块改进历史"
          />
        </div>

        <div v-else-if="impSubView === 'roadmap'" class="usf-filters">
          <select v-model="rmFilters.module" class="comm-select" aria-label="筛选模块">
            <option value="all">全部模块</option>
            <option v-for="(label, key) in taxonomy?.suggestion_modules" :key="key" :value="key">{{ label }}</option>
          </select>
          <select v-model="rmFilters.status" class="comm-select" aria-label="筛选状态">
            <option value="all">全部状态</option>
            <option value="in_progress">开发中</option>
            <option value="upcoming">即将发布</option>
            <option value="planned">规划中</option>
            <option value="evaluating">调研评估中</option>
          </select>
          <span v-if="roadmapUpdatedAt" class="usf-meta-row">
            最近同步：{{ formatTime(roadmapUpdatedAt) }}
          </span>
        </div>
      </div>

      <!-- Improvement Subview 1: 历史记录（默认） -->
      <template v-if="impSubView === 'history'">
        <div v-if="!groupedImpChangelog.length" class="comm-card usf-empty">
          <p v-if="!changelogHasSynced">暂无已同步的模块改进历史，请点击同步获取官方更新日志。</p>
          <p v-else>当前筛选条件下暂无模块改进记录。</p>
          <div class="usf-empty-actions">
            <button v-if="!changelogHasSynced" class="primary-button" type="button" :disabled="syncing" @click="handleSyncNow">
              <Icon name="sync" />
              <span>立即同步</span>
            </button>
            <button
              v-else-if="impClFilters.module !== 'all' || impClFilters.q"
              class="secondary-button"
              type="button"
              @click="impClFilters.module = 'all'; impClFilters.q = ''"
            >
              清空筛选条件
            </button>
            <button class="secondary-button" type="button" @click="impSubView = 'roadmap'">查看即将改进</button>
            <button class="primary-button" type="button" @click="impSubView = 'submit'">提交建议</button>
          </div>
        </div>

        <div v-else class="usf-stack">
          <section v-for="group in groupedImpChangelog" :key="group.version" class="comm-card usf-version-card">
            <div class="usf-version-head">
              <div class="usf-meta-row">
                <span class="usf-version-num">{{ group.version }}</span>
                <span>{{ group.release_date }}</span>
              </div>
              <span class="usf-meta-row">共 {{ group.items.length }} 项改进</span>
            </div>
            <div
              v-for="entry in group.items"
              :key="entry.id"
              class="usf-cl-item"
              :class="{ 'is-mine': entry.related_to_me }"
            >
              <div class="usf-meta-row">
                <span class="comm-badge blue">{{ entry.change_type_label }}</span>
                <span class="comm-badge neutral">{{ entry.module_label }}</span>
                <span v-if="entry.related_to_me" class="comm-badge mine">与我相关</span>
                <span v-if="entry.source_ids.length">关联编号：{{ entry.source_ids.join(', ') }}</span>
              </div>
              <div class="usf-cl-title">{{ entry.title }}</div>
              <p v-if="entry.description" class="usf-card-desc">{{ entry.description }}</p>
            </div>
          </section>
        </div>
      </template>

      <!-- Improvement Subview 2: 即将改进 -->
      <template v-else-if="impSubView === 'roadmap'">
        <div v-if="!roadmapItems.length" class="comm-card usf-empty">
          <p v-if="!roadmapHasSynced">暂未获取管理员的改进计划，请点击下方按钮同步最新官方数据。</p>
          <p v-else>当前筛选条件下暂无公开的改进计划，欢迎向管理员提出你的改进想法。</p>
          <div class="usf-empty-actions">
            <button v-if="!roadmapHasSynced" class="primary-button" type="button" :disabled="syncing" @click="handleSyncNow">
              <Icon name="sync" />
              <span>立即同步</span>
            </button>
            <button
              v-else-if="rmFilters.module !== 'all' || rmFilters.status !== 'all'"
              class="secondary-button"
              type="button"
              @click="rmFilters.module = 'all'; rmFilters.status = 'all'"
            >
              重置筛选
            </button>
            <button class="primary-button" type="button" @click="impSubView = 'submit'">提交改进建议</button>
          </div>
        </div>

        <div v-else class="usf-roadmap-grid">
          <article v-for="item in roadmapItems" :key="item.id" class="comm-card usf-rm-card">
            <div class="usf-row-between">
              <div class="usf-meta-row">
                <span class="comm-badge neutral">{{ item.module_label }}</span>
                <span class="comm-badge" :class="statusBadgeClass(item.status)">{{ item.status_label }}</span>
                <span v-if="item.related_to_me" class="comm-badge mine">来自我的建议</span>
              </div>
              <span class="usf-meta-row">
                {{ item.target_version ? `预计 ${item.target_version}` : '版本待定' }}
              </span>
            </div>
            <h3 class="usf-card-title">{{ item.title }}</h3>
            <p class="usf-card-desc">{{ item.description }}</p>
            <div class="usf-meta-row usf-card-foot">
              <span>来源：{{ item.source === 'user_suggestion' ? '采纳自用户建议' : '管理员规划' }}</span>
              <span v-if="item.linked_suggestion_ids.length">· 关联 {{ item.linked_suggestion_ids.length }} 条建议</span>
            </div>
          </article>
        </div>
      </template>

      <!-- Improvement Subview 3: 提交建议 -->
      <template v-else-if="impSubView === 'submit'">
        <div class="usf-form-layout" @paste="(e) => handlePasteImages(e, 'suggestion', 2)">
          <form class="comm-card" @submit.prevent="handleSubmitSuggestion">
            <div class="usf-form-grid">
              <div class="comm-form-row">
                <label>希望改进的模块 <span class="usf-req">*</span></label>
                <select v-model="sugForm.module" class="comm-select">
                  <option v-for="(label, key) in taxonomy?.suggestion_modules" :key="key" :value="key">{{ label }}</option>
                </select>
              </div>
              <div class="comm-form-row">
                <label>期望优先级</label>
                <div class="usf-choice-row" role="radiogroup" aria-label="期望优先级">
                  <button
                    v-for="(label, key) in taxonomy?.suggestion_priorities"
                    :key="key"
                    type="button"
                    role="radio"
                    :aria-checked="sugForm.priority === key"
                    class="usf-choice"
                    :class="{ active: sugForm.priority === key }"
                    @click="sugForm.priority = String(key)"
                  >
                    {{ label }}
                  </button>
                </div>
              </div>
            </div>

            <div class="comm-form-row">
              <label>建议类型 <span class="usf-req">*</span></label>
              <div class="usf-choice-row" role="radiogroup" aria-label="建议类型">
                <button
                  v-for="(label, key) in taxonomy?.suggestion_categories"
                  :key="key"
                  type="button"
                  role="radio"
                  :aria-checked="sugForm.category === key"
                  class="usf-choice"
                  :class="{ active: sugForm.category === key }"
                  @click="sugForm.category = String(key)"
                >
                  {{ label }}
                </button>
              </div>
            </div>

            <div class="comm-form-row">
              <label>建议标题（5-80 字）<span class="usf-req">*</span></label>
              <input
                v-model="sugForm.title"
                class="comm-input"
                maxlength="80"
                placeholder="例如：希望在口语跟读中支持按句子收藏生词并统一复习"
              />
            </div>

            <div v-if="matchedRoadmapHints.length" class="usf-banner hint">
              <div class="usf-stack" style="gap: 4px">
                <strong>管理员已规划相似改进，你可以先查看：</strong>
                <div v-for="hint in matchedRoadmapHints" :key="hint.id">
                  · [{{ hint.status_label }}] {{ hint.title }}
                  <span v-if="hint.target_version">（预计 {{ hint.target_version }}）</span>
                </div>
              </div>
              <button class="secondary-button" type="button" @click="impSubView = 'roadmap'">去看看</button>
            </div>

            <div class="comm-form-row">
              <label>当前痛点与使用场景（至少 10 字）<span class="usf-req">*</span></label>
              <textarea
                v-model="sugForm.pain_point"
                class="comm-textarea"
                maxlength="1500"
                placeholder="描述你在使用过程中觉得不便的地方，以及在什么场景下遇到..."
              />
            </div>

            <div class="comm-form-row">
              <label>期望的改进方案（选填）</label>
              <textarea
                v-model="sugForm.proposal"
                class="comm-textarea"
                maxlength="1500"
                placeholder="如果你有理想中的交互或功能设想，欢迎补充说明..."
              />
            </div>

            <div class="comm-form-row">
              <label>参考截图或草图（选填，最多 2 张，支持 Ctrl+V 粘贴）</label>
              <div class="usf-upload-box">
                <div class="usf-row-between">
                  <span class="usf-meta-row">PNG / JPG / WEBP，单张 ≤ 5MB（已选 {{ sugFiles.length }}/2）</span>
                  <label class="secondary-button usf-file-btn">
                    <Icon name="upload" />
                    <span>选择图片</span>
                    <input
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      multiple
                      class="usf-file-input"
                      @change="(e) => { const inp = e.target as HTMLInputElement; if (inp.files) addImages('suggestion', inp.files, 2); inp.value = '' }"
                    />
                  </label>
                </div>
                <div v-if="sugFiles.length" class="usf-thumbs">
                  <div v-for="(item, idx) in sugFiles" :key="item.previewUrl" class="usf-thumb-wrap">
                    <img :src="item.previewUrl" :alt="item.file.name" class="usf-thumb" @click="lightboxUrl = item.previewUrl" />
                    <button type="button" class="usf-thumb-del" aria-label="移除图片" @click="removeImage('suggestion', idx)">×</button>
                  </div>
                </div>
              </div>
            </div>

            <div class="usf-form-submit">
              <button class="primary-button" type="submit" :disabled="busy">
                <Icon name="check" />
                <span>{{ busy ? '提交中...' : '提交改进建议' }}</span>
              </button>
            </div>
          </form>

          <aside class="comm-card">
            <h3 class="usf-sidebar-title">
              「{{ taxonomy?.suggestion_modules[sugForm.module] || sugForm.module }}」近期官方计划
            </h3>
            <p v-if="!moduleRoadmapPreview.length" class="usf-card-desc">
              该模块目前暂无公开中的改进计划，你的建议很有可能成为下一阶段优先改进项！
            </p>
            <div v-else class="usf-stack" style="gap: 10px">
              <div v-for="rm in moduleRoadmapPreview" :key="rm.id" class="usf-preview-item">
                <div class="usf-row-between">
                  <span class="comm-badge" :class="statusBadgeClass(rm.status)">{{ rm.status_label }}</span>
                  <span class="usf-meta-row">{{ rm.target_version || '版本待定' }}</span>
                </div>
                <div class="usf-preview-title">{{ rm.title }}</div>
              </div>
            </div>
          </aside>
        </div>
      </template>

      <!-- Improvement Subview 4: 我的反馈（主从详情布局） -->
      <template v-else>
        <div class="fb-split">
          <!-- 左侧：我的改进建议列表 -->
          <div class="comm-card fb-pane">
            <div class="fb-pane-head">
              <h2>我的改进建议（{{ mySugItems.length }}）</h2>
              <div class="fb-filter-pills" role="group" aria-label="按状态筛选改进建议">
                <button
                  type="button"
                  class="fb-filter-pill"
                  :class="{ active: mySugStatusFilter === 'all' }"
                  @click="mySugStatusFilter = 'all'"
                >
                  全部 {{ mySugItems.length }}
                </button>
                <button
                  type="button"
                  class="fb-filter-pill"
                  :class="{ active: mySugStatusFilter === 'pending' }"
                  @click="mySugStatusFilter = 'pending'"
                >
                  待评估
                </button>
                <button
                  type="button"
                  class="fb-filter-pill"
                  :class="{ active: mySugStatusFilter === 'planned' }"
                  @click="mySugStatusFilter = 'planned'"
                >
                  已纳入计划
                </button>
                <button
                  type="button"
                  class="fb-filter-pill"
                  :class="{ active: mySugStatusFilter === 'in_progress' }"
                  @click="mySugStatusFilter = 'in_progress'"
                >
                  开发中
                </button>
                <button
                  type="button"
                  class="fb-filter-pill"
                  :class="{ active: mySugStatusFilter === 'shipped' }"
                  @click="mySugStatusFilter = 'shipped'"
                >
                  已上线
                </button>
              </div>
            </div>

            <div v-if="!mySugItems.length" class="usf-empty">
              <p>你还没有提交过模块改进建议。</p>
              <button class="primary-button" type="button" @click="impSubView = 'submit'">提交建议</button>
            </div>
            <div v-else-if="!filteredMySugItems.length" class="usf-empty">
              <p>当前筛选条件下暂无改进建议记录。</p>
              <button class="secondary-button" type="button" @click="mySugStatusFilter = 'all'">查看全部</button>
            </div>
            <div
              v-else
              class="fb-list-scroll"
              role="listbox"
              aria-label="我的改进建议列表"
              @keydown="(e) => onMineListKeydown(e, 'suggestion')"
            >
              <button
                v-for="item in filteredMySugItems"
                :key="item.id"
                type="button"
                role="option"
                :aria-selected="selectedSugMine?.id === item.id"
                class="fb-list-item"
                :class="{ 'is-selected': selectedSugMine?.id === item.id }"
                @click="selectedSugMineId = item.id"
              >
                <div class="fb-list-top">
                  <span class="fb-list-title">{{ item.title }}</span>
                  <span class="comm-badge" :class="statusBadgeClass(item.status)" style="flex-shrink: 0">
                    {{ item.status_label }}
                  </span>
                </div>
                <div class="fb-list-sub">
                  <span class="comm-badge neutral">{{ item.module_label }}</span>
                  <span v-if="item.category_label" class="comm-badge blue">{{ item.category_label }}</span>
                  <span v-if="item.delivery_status === 'queued'" class="comm-badge amber">待同步</span>
                  <span v-if="item.shipped_version" class="comm-badge green">上线于 {{ item.shipped_version }}</span>
                </div>
                <div v-if="item.pain_point" class="fb-list-snippet">{{ item.pain_point }}</div>
                <div class="fb-list-meta">
                  <span>{{ item.id }}</span>
                  <span>{{ formatTime(item.created_at) }}</span>
                </div>
              </button>
            </div>
          </div>

          <!-- 右侧：改进建议详细信息 -->
          <aside class="comm-card fb-pane" aria-label="改进建议详细信息">
            <div v-if="selectedSugMine" class="fb-detail-scroll">
              <div class="fb-detail-head">
                <div>
                  <div class="fb-detail-badges">
                    <span class="comm-badge neutral">{{ selectedSugMine.module_label }}</span>
                    <span v-if="selectedSugMine.category_label" class="comm-badge blue">
                      {{ selectedSugMine.category_label }}
                    </span>
                    <span class="comm-badge" :class="statusBadgeClass(selectedSugMine.status)">
                      {{ selectedSugMine.status_label }}
                    </span>
                    <span v-if="selectedSugMine.delivery_status === 'queued'" class="comm-badge amber">本地待同步</span>
                    <span class="small muted">{{ selectedSugMine.id }}</span>
                  </div>
                  <h2>{{ selectedSugMine.title }}</h2>
                  <div class="fb-detail-exam-sub">
                    提交于 {{ formatTime(selectedSugMine.created_at) }}
                    <template v-if="selectedSugMine.official_updated_at">
                      · 官方最近更新 {{ formatTime(selectedSugMine.official_updated_at) }}
                    </template>
                  </div>
                </div>
                <div class="usf-empty-actions">
                  <button
                    v-if="selectedSugMine.roadmap_id"
                    class="secondary-button"
                    type="button"
                    @click="impSubView = 'roadmap'"
                  >
                    查看改进计划
                  </button>
                  <button
                    v-if="selectedSugMine.delivery_status === 'queued'"
                    class="primary-button"
                    type="button"
                    :disabled="busy"
                    @click="handleRetryMine(selectedSugMine.id)"
                  >
                    立即重传
                  </button>
                </div>
              </div>

              <div class="fb-meta-grid">
                <div class="fb-meta-cell">
                  <span>希望改进模块</span>
                  <strong>{{ selectedSugMine.module_label }}</strong>
                </div>
                <div class="fb-meta-cell">
                  <span>建议类型 / 期望优先级</span>
                  <strong>
                    {{ selectedSugMine.category_label || '—' }}
                    <template v-if="selectedSugMine.priority_label"> · {{ selectedSugMine.priority_label }}</template>
                  </strong>
                </div>
                <div class="fb-meta-cell">
                  <span>关联计划 / 上线版本</span>
                  <strong>
                    {{
                      selectedSugMine.shipped_version
                        ? `已上线 ${selectedSugMine.shipped_version}`
                        : selectedSugMine.roadmap_id || '暂未关联计划'
                    }}
                  </strong>
                </div>
                <div class="fb-meta-cell">
                  <span>投递与同步状态</span>
                  <strong>
                    {{
                      selectedSugMine.delivery_status === 'queued'
                        ? '离线暂存（待同步发送）'
                        : selectedSugMine.official_updated_at
                          ? '已同步官方最新状态'
                          : '已投递评估队列'
                    }}
                  </strong>
                </div>
              </div>

              <div class="fb-detail-section">
                <div class="fb-detail-section-title">
                  <span>我提交的改进建议详情</span>
                </div>

                <div v-if="selectedSugMine.pain_point" class="fb-detail-field">
                  <span class="fb-detail-label">当前痛点与使用场景</span>
                  <div class="fb-detail-note">{{ selectedSugMine.pain_point }}</div>
                </div>

                <div v-if="selectedSugMine.proposal" class="fb-detail-field">
                  <span class="fb-detail-label">期望的改进方案</span>
                  <div class="fb-quote-after">{{ selectedSugMine.proposal }}</div>
                </div>

                <div v-if="selectedSugMine.attachments.length" class="fb-detail-field">
                  <span class="fb-detail-label">参考截图或草图（点击查看大图）</span>
                  <div class="usf-thumbs">
                    <div v-for="att in selectedSugMine.attachments" :key="att.filename" class="fb-screenshot-wrap">
                      <img
                        :src="att.url"
                        :alt="att.original_filename"
                        class="fb-screenshot-thumb"
                        @click="lightboxUrl = att.url"
                      />
                    </div>
                  </div>
                </div>
              </div>

              <div class="fb-detail-section is-resolution">
                <div class="fb-detail-section-title">
                  <span>官方评估进度与回复</span>
                  <span v-if="selectedSugMine.shipped_version" class="comm-badge green">
                    已上线 {{ selectedSugMine.shipped_version }}
                  </span>
                </div>
                <div v-if="selectedSugMine.admin_reply" class="fb-detail-note">
                  {{ selectedSugMine.admin_reply }}
                </div>
                <div v-else-if="selectedSugMine.delivery_status === 'queued'" class="fb-detail-note">
                  当前建议暂存在本地待同步队列{{ selectedSugMine.delivery_error ? `（${selectedSugMine.delivery_error}）` : '' }}，请点击右上角「立即重传」或连接同步源后自动发送。
                </div>
                <div v-else class="fb-detail-note muted">
                  建议已送达管理员评估队列，暂未填写回复说明；可点击页面右上角「同步最新计划与状态」获取最新评估进展。
                </div>
              </div>
            </div>

            <div v-else class="fb-empty-detail">
              <strong>暂无可展示的建议详情</strong>
              <span class="small">请在左侧选择一条改进建议查看详细内容，或点击上方「提交建议」新建建议。</span>
            </div>
          </aside>
        </div>
      </template>
    </template>

    <!-- Lightbox -->
    <div v-if="lightboxUrl" class="usf-lightbox" @click="lightboxUrl = null">
      <img :src="lightboxUrl" alt="图片大图预览" />
    </div>
  </section>
</template>

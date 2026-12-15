<script setup lang="ts">
import { ref, computed, watch, onMounted, onActivated, onBeforeUnmount } from 'vue'
import type { MyFeedbackItem } from '../../../api/community-types'
import { communityApi } from '../../../api/modules/community'
import { showConfirm, showError, showSuccess } from '../../../composables/useFeedbackPopup'
import Icon from '../../../components/Icon.vue'
import { formatTime } from '../../../utils/format'
import './styles/community.css'

type StatusFilter = 'all' | 'pending' | 'fixed' | 'ignored'

const PART_LABELS: Record<string, string> = {
  writing: '作文',
  listening: '听力',
  reading_a: '选词填空',
  reading_b: '段落匹配',
  reading_c: '仔细阅读',
  translation: '翻译',
}

const myItems = ref<MyFeedbackItem[]>([])
const loading = ref(false)
const syncing = ref(false)
const withdrawingId = ref<string | null>(null)
const statusFilter = ref<StatusFilter>('all')
const partFilter = ref<string>('all')
const selectedId = ref<string>('')
const brokenScreenshotIds = ref<Record<string, boolean>>({})
const lightboxUrl = ref('')

function isFixedStatus(status: string): boolean {
  return status === 'resolved' || status === 'fixed'
}

const filterCounts = computed(() => ({
  all: myItems.value.length,
  pending: myItems.value.filter(i => i.status === 'pending').length,
  fixed: myItems.value.filter(i => isFixedStatus(i.status)).length,
  ignored: myItems.value.filter(i => i.status === 'ignored').length,
}))

const filteredItems = computed(() => {
  return myItems.value.filter(i => {
    if (statusFilter.value === 'fixed') {
      if (!isFixedStatus(i.status)) return false
    } else if (statusFilter.value !== 'all' && i.status !== statusFilter.value) {
      return false
    }
    if (partFilter.value !== 'all' && partKeyOf(i) !== partFilter.value) {
      return false
    }
    return true
  })
})

const selectedItem = computed(
  () => filteredItems.value.find(i => i.id === selectedId.value) ?? filteredItems.value[0] ?? null,
)

watch(
  filteredItems,
  list => {
    if (!list.length) {
      selectedId.value = ''
    } else if (!list.some(i => i.id === selectedId.value)) {
      selectedId.value = list[0].id
    }
  },
  { immediate: true },
)

function partKeyOf(item: MyFeedbackItem): string {
  const d = item.details || {}
  const raw = d.part_key || d.part
  if (typeof raw === 'string' && raw.trim()) return raw.trim()
  if (item.category === 'audio') return 'listening'
  return ''
}

function partLabelOf(item: MyFeedbackItem): string {
  const lbl = detailText(item, 'part_label', 'meta_field_label')
  if (lbl) return lbl
  const key = partKeyOf(item)
  return key ? PART_LABELS[key] || key : ''
}

function detailText(item: MyFeedbackItem, ...keys: string[]): string {
  const d = item.details || {}
  for (const key of keys) {
    const val = d[key]
    if (typeof val === 'string' && val.trim()) return val.trim()
  }
  return ''
}

function detailPageNumber(item: MyFeedbackItem): number | null {
  const val = item.details?.page_number
  if (typeof val === 'number' && Number.isFinite(val) && val >= 1) return Math.floor(val)
  if (typeof val === 'string' && /^\d+$/.test(val.trim())) return Number(val.trim())
  return null
}

function formatAudioTime(item: MyFeedbackItem): string {
  const ts = item.details?.timestamp
  if (typeof ts === 'string' && ts.trim()) return ts.trim()
  const secVal = item.details?.timestamp_sec
  const sec =
    typeof secVal === 'number'
      ? secVal
      : typeof secVal === 'string' && /^\d+$/.test(secVal.trim())
        ? Number(secVal.trim())
        : null
  if (sec === null || !Number.isFinite(sec) || sec < 0) return ''
  const total = Math.floor(sec)
  const mins = Math.floor(total / 60)
  const rem = total % 60
  return `${String(mins).padStart(2, '0')}:${String(rem).padStart(2, '0')}`
}

function hasBbox(item: MyFeedbackItem): boolean {
  const bbox = item.details?.bbox
  if (!bbox) return false
  if (Array.isArray(bbox)) return bbox.length > 0
  if (typeof bbox === 'object') return Object.keys(bbox as Record<string, unknown>).length > 0
  return false
}

function screenshotUrlOf(item: MyFeedbackItem): string {
  if (!item.local_screenshot_id || brokenScreenshotIds.value[item.id]) return ''
  return `/api/feedback/screenshots/${encodeURIComponent(item.local_screenshot_id)}`
}

function snippetOf(item: MyFeedbackItem): string {
  const text = detailText(item, 'description', 'note', 'suggested_text', 'suggestion', 'original_text', 'current_value')
  if (text) return text
  const page = detailPageNumber(item)
  if (page !== null) return `第 ${page} 页 · ${item.subtype}`
  const ts = formatAudioTime(item)
  if (ts) return `音频 ${ts} · ${item.subtype}`
  return item.subtype
}

function badgeClass(status: string): string {
  if (isFixedStatus(status)) return 'green'
  if (status === 'ignored') return 'neutral'
  return 'amber'
}

function onListKeydown(e: KeyboardEvent) {
  if (!filteredItems.value.length) return
  if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
  e.preventDefault()
  const idx = filteredItems.value.findIndex(i => i.id === selectedItem.value?.id)
  if (idx < 0) {
    selectedId.value = filteredItems.value[0].id
    return
  }
  const nextIdx = e.key === 'ArrowDown' ? Math.min(idx + 1, filteredItems.value.length - 1) : Math.max(idx - 1, 0)
  selectedId.value = filteredItems.value[nextIdx].id
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && lightboxUrl.value) {
    lightboxUrl.value = ''
  }
}

async function loadMyFeedback() {
  loading.value = true
  try {
    const res = await communityApi.myFeedback()
    myItems.value = res.items
  } catch (e) {
    showError('加载报错记录失败', (e as Error).message)
  } finally {
    loading.value = false
  }
}

async function syncMyFeedback() {
  syncing.value = true
  try {
    const res = await communityApi.syncFeedback()
    myItems.value = res.items
    showSuccess(
      '同步完成',
      res.pruned > 0 ? `已同步最新报错状态，并清理 ${res.pruned} 条远端已删除记录。` : '已同步最新报错状态。',
    )
  } catch (e) {
    showError('同步失败', (e as Error).message)
  } finally {
    syncing.value = false
  }
}

async function withdraw(item: MyFeedbackItem) {
  if (item.status !== 'pending' || withdrawingId.value) return
  if (
    !(await showConfirm({
      title: '撤回报错工单',
      message: `确认撤回报错工单「${item.exam_title} · ${item.subtype}」（${item.id}）吗？`,
      tone: 'warn',
      confirmText: '确认撤回',
      confirmVariant: 'danger',
    }))
  ) {
    return
  }
  withdrawingId.value = item.id
  try {
    await communityApi.withdrawFeedback(item.id)
    myItems.value = myItems.value.filter(i => i.id !== item.id)
    showSuccess('撤回成功', `已撤回报错工单 ${item.id}。`)
  } catch (e) {
    showError('撤回报错失败', (e as Error).message)
  } finally {
    withdrawingId.value = null
  }
}

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  void loadMyFeedback()
})
onActivated(() => {
  void loadMyFeedback()
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <section class="community-page fb-page">
    <div class="community-header">
      <div>
        <h1>报错纠错</h1>
        <p>查看您提交的报错工单详细信息与处理进度（如需提交新报错，请在对应试卷的「本地修订」页面中操作）。</p>
      </div>
      <div class="community-actions">
        <button class="secondary-button" type="button" :disabled="loading || syncing" @click="syncMyFeedback">
          <Icon name="sync" />
          <span>{{ syncing ? '同步中...' : '同步最新报错状态' }}</span>
        </button>
      </div>
    </div>

    <div class="fb-split">
      <!-- 左侧：报错条目列表 -->
      <div class="comm-card fb-pane">
        <div class="fb-pane-head">
          <h2>我的报错记录（{{ filteredItems.length }}）</h2>
          <div v-if="myItems.length" class="fb-filter-pills" role="tablist" aria-label="报错状态筛选">
            <button
              type="button"
              class="fb-filter-pill"
              :class="{ active: statusFilter === 'all' }"
              @click="statusFilter = 'all'"
            >
              全部 {{ filterCounts.all }}
            </button>
            <button
              type="button"
              class="fb-filter-pill"
              :class="{ active: statusFilter === 'pending' }"
              @click="statusFilter = 'pending'"
            >
              待处理 {{ filterCounts.pending }}
            </button>
            <button
              type="button"
              class="fb-filter-pill"
              :class="{ active: statusFilter === 'fixed' }"
              @click="statusFilter = 'fixed'"
            >
              已修复 {{ filterCounts.fixed }}
            </button>
            <button
              v-if="filterCounts.ignored > 0"
              type="button"
              class="fb-filter-pill"
              :class="{ active: statusFilter === 'ignored' }"
              @click="statusFilter = 'ignored'"
            >
              已忽略 {{ filterCounts.ignored }}
            </button>
            <select
              v-model="partFilter"
              class="comm-select"
              style="padding:3px 8px;font-size:12px;min-height:28px"
              aria-label="按试题类型筛选"
            >
              <option value="all">全部试题类型</option>
              <option v-for="(label, key) in PART_LABELS" :key="key" :value="key">{{ label }}</option>
            </select>
          </div>
        </div>

        <p v-if="loading && !myItems.length" class="muted small" style="margin-top:12px">正在加载报错记录…</p>
        <p v-else-if="!myItems.length" class="muted small" style="margin-top:12px">您尚未提交过报错工单。</p>
        <p v-else-if="!filteredItems.length" class="muted small" style="margin-top:12px">当前筛选条件下暂无报错记录。</p>

        <div
          v-else
          class="fb-list-scroll"
          role="listbox"
          aria-label="我的报错记录列表"
          @keydown="onListKeydown"
        >
          <button
            v-for="item in filteredItems"
            :key="item.id"
            type="button"
            role="option"
            :aria-selected="selectedItem?.id === item.id"
            class="fb-list-item"
            :class="{ 'is-selected': selectedItem?.id === item.id }"
            @click="selectedId = item.id"
          >
            <div class="fb-list-top">
              <span class="fb-list-title">{{ item.exam_title }}</span>
              <span class="comm-badge" :class="badgeClass(item.status)" style="flex-shrink:0">{{ item.status_label }}</span>
            </div>
            <div class="fb-list-sub">
              <span class="comm-badge neutral">{{ item.category_label }}</span>
              <span v-if="partLabelOf(item)" class="comm-badge neutral">{{ partLabelOf(item) }}</span>
              <span>{{ item.subtype }}</span>
              <span v-if="detailText(item, 'question_no', 'question_ref')" class="fb-loc-chip" style="padding:1px 6px;font-size:11px">
                {{ detailText(item, 'question_no', 'question_ref') }}
              </span>
              <span v-else-if="detailPageNumber(item) !== null" class="fb-loc-chip" style="padding:1px 6px;font-size:11px">
                第 {{ detailPageNumber(item) }} 页
              </span>
              <span v-else-if="formatAudioTime(item)" class="fb-loc-chip" style="padding:1px 6px;font-size:11px">
                {{ formatAudioTime(item) }}
              </span>
            </div>
            <div class="fb-list-snippet"><span class="comm-badge neutral" style="margin-right:6px;vertical-align:1px">问题描述</span>{{ snippetOf(item) }}</div>
            <div class="fb-list-meta">
              <span>{{ item.id }}</span>
              <span>{{ formatTime(item.created_at) }}</span>
            </div>
          </button>
        </div>
      </div>

      <!-- 右侧：报错详细信息 -->
      <aside class="comm-card fb-pane" aria-label="报错工单详细信息">
        <div v-if="selectedItem" class="fb-detail-scroll">
          <div class="fb-detail-head">
            <div>
              <div class="fb-detail-badges">
                <span class="comm-badge neutral">{{ selectedItem.category_label }}</span>
                <span class="comm-badge" :class="badgeClass(selectedItem.status)">{{ selectedItem.status_label }}</span>
                <span v-if="selectedItem.close_reason_label" class="comm-badge neutral">{{ selectedItem.close_reason_label }}</span>
                <span class="small muted">{{ selectedItem.id }}</span>
              </div>
              <h2>{{ selectedItem.subtype }}</h2>
              <div class="fb-detail-exam-sub">{{ selectedItem.exam_title }}（{{ selectedItem.exam_id }}）</div>
            </div>
            <button
              v-if="selectedItem.status === 'pending'"
              type="button"
              class="secondary-button"
              style="padding:5px 12px;font-size:12.5px"
              :disabled="withdrawingId === selectedItem.id"
              @click="withdraw(selectedItem)"
            >
              {{ withdrawingId === selectedItem.id ? '撤回中…' : '撤回工单' }}
            </button>
          </div>

          <div class="fb-meta-grid">
            <div class="fb-meta-cell">
              <span>所属试卷</span>
              <strong>{{ selectedItem.exam_title }}（{{ selectedItem.exam_id }}）</strong>
            </div>
            <div class="fb-meta-cell">
              <span>试题类型 / 定位</span>
              <strong>
                {{ partLabelOf(selectedItem) || '整卷 / 未指定板块' }}
                <template v-if="detailText(selectedItem, 'question_no', 'question_ref')"> · {{ detailText(selectedItem, 'question_no', 'question_ref') }}</template>
                <template v-else-if="detailPageNumber(selectedItem) !== null"> · 第 {{ detailPageNumber(selectedItem) }} 页</template>
                <template v-else-if="formatAudioTime(selectedItem)"> · {{ formatAudioTime(selectedItem) }}</template>
              </strong>
            </div>
            <div class="fb-meta-cell">
              <span>报错版本 / 修复版本</span>
              <strong>
                {{ selectedItem.exam_version || (selectedItem.revision ? `v${selectedItem.revision}` : '—') }}
                <template v-if="selectedItem.fixed_version || selectedItem.fixed_revision">
                  → 修复于 {{ selectedItem.fixed_version || `v${selectedItem.fixed_revision}` }}
                </template>
              </strong>
            </div>
            <div class="fb-meta-cell">
              <span>提交时间 / 最近更新</span>
              <strong>{{ formatTime(selectedItem.created_at) }} · {{ formatTime(selectedItem.updated_at) }}</strong>
            </div>
            <div class="fb-meta-cell">
              <span>投递与同步状态</span>
              <strong>{{ selectedItem.synced_from_official ? '已同步官方状态' : selectedItem.delivered ? '已投递审核队列' : '仅本地记录' }}</strong>
            </div>
          </div>

          <div class="fb-detail-section">
            <div class="fb-detail-section-title">
              <span>我上传的报错详情</span>
              <div class="fb-detail-chips">
                <span v-if="partLabelOf(selectedItem)" class="fb-loc-chip">
                  试题类型：{{ partLabelOf(selectedItem) }}
                </span>
                <span v-if="detailText(selectedItem, 'question_no', 'question_ref')" class="fb-loc-chip">
                  题号：{{ detailText(selectedItem, 'question_no', 'question_ref') }}
                </span>
                <span v-if="detailPageNumber(selectedItem) !== null" class="fb-loc-chip">
                  第 {{ detailPageNumber(selectedItem) }} 页
                </span>
                <span v-if="formatAudioTime(selectedItem)" class="fb-loc-chip">
                  音频时间点：{{ formatAudioTime(selectedItem) }}
                </span>
                <span v-if="hasBbox(selectedItem)" class="fb-loc-chip">
                  已框选 PDF 区域
                </span>
              </div>
            </div>

            <div v-if="detailText(selectedItem, 'original_text', 'current_value')" class="fb-detail-field">
              <span class="fb-detail-label">{{ selectedItem.category === 'metadata' ? '当前错误标注' : '原始错误内容' }}</span>
              <div class="fb-quote-before">{{ detailText(selectedItem, 'original_text', 'current_value') }}</div>
            </div>

            <div v-if="detailText(selectedItem, 'suggested_text', 'suggestion')" class="fb-detail-field">
              <span class="fb-detail-label">建议修改为</span>
              <div class="fb-quote-after">{{ detailText(selectedItem, 'suggested_text', 'suggestion') }}</div>
            </div>

            <div v-if="detailText(selectedItem, 'description', 'note')" class="fb-detail-field">
              <span class="fb-detail-label">问题描述 / 补充说明</span>
              <div class="fb-detail-note">{{ detailText(selectedItem, 'description', 'note') }}</div>
            </div>

            <div v-if="screenshotUrlOf(selectedItem)" class="fb-detail-field">
              <span class="fb-detail-label">附带截图（点击放大）</span>
              <div class="fb-screenshot-wrap">
                <img
                  :src="screenshotUrlOf(selectedItem)"
                  :alt="`${selectedItem.id} 报错截图`"
                  class="fb-screenshot-thumb"
                  @click="lightboxUrl = screenshotUrlOf(selectedItem)"
                  @error="brokenScreenshotIds[selectedItem.id] = true"
                />
              </div>
            </div>

            <p
              v-if="
                !detailText(selectedItem, 'original_text', 'current_value') &&
                  !detailText(selectedItem, 'suggested_text', 'suggestion') &&
                  !detailText(selectedItem, 'description', 'note') &&
                  !screenshotUrlOf(selectedItem)
              "
              class="small muted"
              style="margin:0"
            >
              该工单未附带额外文本说明或截图。
            </p>
          </div>

          <div v-if="selectedItem.resolution_note || selectedItem.close_reason_label" class="fb-detail-section is-resolution">
            <div class="fb-detail-section-title">
              <span>官方处理结果</span>
            </div>
            <div class="fb-detail-note">
              <template v-if="selectedItem.close_reason_label">[{{ selectedItem.close_reason_label }}] </template>
              {{ selectedItem.resolution_note || '已处理完成' }}
            </div>
          </div>
        </div>

        <div v-else class="fb-empty-detail">
          <strong>{{ loading ? '正在加载报错记录…' : '暂无可展示的报错详情' }}</strong>
          <span class="small">请在左侧选择一条报错记录查看详细信息。</span>
        </div>
      </aside>
    </div>

    <div
      v-if="lightboxUrl"
      class="fb-lightbox"
      role="dialog"
      aria-modal="true"
      aria-label="报错截图大图预览"
      @click.self="lightboxUrl = ''"
    >
      <button type="button" class="fb-lightbox-close" @click="lightboxUrl = ''">关闭 (Esc)</button>
      <img :src="lightboxUrl" alt="报错截图高清预览" />
    </div>
  </section>
</template>

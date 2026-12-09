<script setup lang="ts">
import { ref, computed, onMounted, onActivated, onBeforeUnmount } from 'vue'
import type { CommunityPatchDetail, CommunityPatchItem, PatchContentSlide } from '../../../api/community-types'
import type { Part } from '../../../api/types'
import { communityApi } from '../../../api/modules/community'
import { showConfirm, showError, showSuccess } from '../../../composables/useFeedbackPopup'
import Icon from '../../../components/Icon.vue'
import PatchSlideContent from './components/PatchSlideContent.vue'
import {
  cleanPatchNote as cleanNote,
  patchVersionLabel,
} from '../../../utils/patchFormat'
import './styles/community.css'
import './override/styles/override-modules.css'

const items = ref<CommunityPatchItem[]>([])
const query = ref('')
const levelFilter = ref<'all' | 'cet4' | 'cet6'>('all')
const kindFilter = ref<'all' | 'exam_patch' | 'answer_patch'>('all')
const versionFilter = ref('all')
const onlyMine = ref(false)
const activeDetail = ref<CommunityPatchDetail | null>(null)
const slideIndex = ref(0)
const diffModalSlide = ref<PatchContentSlide | null>(null)
const busy = ref(false)
const refreshing = ref(false)
const withdrawingId = ref<string | null>(null)

function patchLevel(patch: CommunityPatchItem): 'cet4' | 'cet6' | '' {
  if (patch.level === 'cet4' || patch.level === 'cet6') return patch.level
  if (patch.exam_id?.startsWith('cet4-')) return 'cet4'
  if (patch.exam_id?.startsWith('cet6-')) return 'cet6'
  return ''
}

const availableVersions = computed(() => {
  const set = new Set<string>()
  for (const item of items.value) {
    set.add(patchVersionLabel(item))
  }
  return [...set].sort((a, b) => b.localeCompare(a, undefined, { numeric: true }))
})

const myCount = computed(() => items.value.filter(i => i.is_mine).length)

const hasActiveFilter = computed(
  () =>
    query.value.trim() !== '' ||
    levelFilter.value !== 'all' ||
    kindFilter.value !== 'all' ||
    versionFilter.value !== 'all' ||
    onlyMine.value,
)

function resetFilters() {
  query.value = ''
  levelFilter.value = 'all'
  kindFilter.value = 'all'
  versionFilter.value = 'all'
  onlyMine.value = false
}

const displayedItems = computed(() => {
  const q = query.value.trim().replace(/\s+/g, '').toLowerCase()
  return items.value.filter(p => {
    if (onlyMine.value && !p.is_mine) return false
    if (levelFilter.value !== 'all' && patchLevel(p) !== levelFilter.value) return false
    if (kindFilter.value !== 'all' && (p.patch_kind || 'exam_patch') !== kindFilter.value) return false
    if (versionFilter.value !== 'all' && patchVersionLabel(p) !== versionFilter.value) return false
    if (!q) return true
    const haystack = [
      p.exam_title,
      p.exam_id,
      p.patch_id,
      p.note,
      p.summary_text,
      ...p.changed_part_labels,
    ]
      .join(' ')
      .replace(/\s+/g, '')
      .toLowerCase()
    return haystack.includes(q)
  })
})

const slides = computed<PatchContentSlide[]>(() => activeDetail.value?.slides || [])
const currentSlide = computed<PatchContentSlide | null>(() => slides.value[slideIndex.value] || null)

function prevSlide() {
  if (slides.value.length <= 1) return
  slideIndex.value = (slideIndex.value - 1 + slides.value.length) % slides.value.length
}

function nextSlide() {
  if (slides.value.length <= 1) return
  slideIndex.value = (slideIndex.value + 1) % slides.value.length
}

function openDiffModal(slide: PatchContentSlide) {
  diffModalSlide.value = slide
}

function closeDiffModal() {
  diffModalSlide.value = null
}

function handleKeydown(ev: KeyboardEvent) {
  if (ev.key === 'Escape' && diffModalSlide.value) {
    closeDiffModal()
  }
}

async function load() {
  try {
    const res = await communityApi.listPatches()
    items.value = res.items
  } catch (e) {
    showError('加载社区补丁失败', (e as Error).message)
  }
}

async function withdrawUploaded(patch: CommunityPatchItem) {
  if (!patch.is_mine || patch.status === 'merged' || withdrawingId.value) return
  if (
    !(await showConfirm({
      title: '撤回社区补丁',
      message: `确认撤回已上传的补丁「${patch.exam_title} · ${patch.patch_kind_label || '社区补丁'}」（${patch.patch_id}）吗？`,
      tone: 'warn',
      confirmText: '确认撤回',
      confirmVariant: 'danger',
    }))
  ) {
    return
  }
  withdrawingId.value = patch.patch_id
  try {
    await communityApi.withdrawMyPatch(patch.patch_id)
    if (activeDetail.value?.patch_id === patch.patch_id) {
      activeDetail.value = null
      closeDiffModal()
    }
    await load()
    showSuccess('撤回补丁成功', `已撤回社区补丁 ${patch.patch_id}。`)
  } catch (e) {
    showError('撤回补丁失败', (e as Error).message)
  } finally {
    withdrawingId.value = null
  }
}

async function refreshIndex() {
  refreshing.value = true
  try {
    await communityApi.refreshPatches()
    await load()
  } catch (e) {
    showError('刷新社区补丁索引失败', (e as Error).message)
  } finally {
    refreshing.value = false
  }
}

async function openDetail(patchId: string) {
  try {
    const detail = await communityApi.getPatch(patchId)
    activeDetail.value = detail
    slideIndex.value = 0
    diffModalSlide.value = null
  } catch (e) {
    showError('读取补丁详情失败', (e as Error).message)
  }
}

async function applyParts(parts: Part[], confirmOverwrite = false) {
  if (!activeDetail.value || !parts.length) return
  busy.value = true
  try {
    await communityApi.applyPatch(activeDetail.value.patch_id, {
      parts,
      confirm_overwrite: confirmOverwrite,
    })
    showSuccess('应用补丁成功', `已将补丁 ${activeDetail.value.patch_id} 应用至本机。`)
    window.dispatchEvent(new Event('exam-catalogue-changed'))
    await load()
    await openDetail(activeDetail.value.patch_id)
  } catch (e) {
    const typed = e as Error & { status?: number }
    if (typed.status === 409 && !confirmOverwrite) {
      if (
        await showConfirm({
          title: '覆盖本地修改',
          message: `${typed.message}\n\n是否确认覆盖现有本地修改？`,
          tone: 'warn',
          confirmText: '确认覆盖',
          confirmVariant: 'danger',
        })
      ) {
        await applyParts(parts, true)
      }
    } else {
      showError('应用补丁失败', typed.message)
    }
  } finally {
    busy.value = false
  }
}

async function revert(patchId: string) {
  busy.value = true
  try {
    await communityApi.revertPatch(patchId)
    showSuccess('已撤销补丁', '已撤销社区补丁并还原为官方基线。')
    window.dispatchEvent(new Event('exam-catalogue-changed'))
    await load()
    if (activeDetail.value?.patch_id === patchId) await openDetail(patchId)
  } catch (e) {
    showError('撤销补丁失败', (e as Error).message)
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  window.addEventListener('keydown', handleKeydown)
  void load()
})
onActivated(() => { void load() })
onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleKeydown)
})
</script>

<template>
  <section class="community-page">
    <div class="community-header">
      <div>
        <h1>社区补丁</h1>
        <p>免审共享试卷正文与答案数据修改，可按级别、类型与基准版本筛选并按题型覆盖应用。</p>
      </div>
      <div class="community-actions">
        <button class="secondary-button" :disabled="refreshing" @click="refreshIndex">
          <Icon name="refresh" />{{ refreshing ? '刷新中…' : '刷新索引' }}
        </button>
      </div>
    </div>

    <div class="patch-filter-bar">
      <input
        v-model="query"
        type="search"
        class="comm-input patch-filter-search"
        aria-label="搜索补丁"
        placeholder="搜索试卷标题、年份或修改说明"
      />
      <select v-model="levelFilter" class="comm-select patch-filter-select" aria-label="按考试级别筛选">
        <option value="all">全部级别</option>
        <option value="cet4">四级 (CET-4)</option>
        <option value="cet6">六级 (CET-6)</option>
      </select>
      <select v-model="kindFilter" class="comm-select patch-filter-select" aria-label="按补丁类型筛选">
        <option value="all">全部类型</option>
        <option value="exam_patch">试卷补丁</option>
        <option value="answer_patch">答案补丁</option>
      </select>
      <select v-model="versionFilter" class="comm-select patch-filter-select" aria-label="按基于版本筛选">
        <option value="all">全部版本</option>
        <option v-for="ver in availableVersions" :key="ver" :value="ver">基于 {{ ver }}</option>
      </select>
      <button
        type="button"
        class="patch-mine-toggle"
        :class="{ active: onlyMine }"
        @click="onlyMine = !onlyMine"
      >
        我上传的（{{ myCount }}）
      </button>
      <button v-if="hasActiveFilter" type="button" class="text-button" @click="resetFilters">清空筛选</button>
    </div>

    <div class="comm-split patches-split">
      <!-- 左侧：精简补丁列表 -->
      <div class="comm-card patch-list-pane">
        <div class="patch-pane-head">
          <h2>补丁列表（{{ displayedItems.length }}）</h2>
        </div>
        <p v-if="!displayedItems.length" class="muted small" style="margin-top:10px">
          {{ hasActiveFilter ? '没有符合当前筛选条件的补丁，可尝试清空筛选。' : '暂无社区补丁，可点击右上角「刷新索引」或在「试卷修订」发布补丁。' }}
        </p>
        <div v-else class="comm-list" style="margin-top:10px">
          <article
            v-for="p in displayedItems"
            :key="p.patch_id"
            role="button"
            tabindex="0"
            class="patch-item-card"
            :class="{ selected: activeDetail?.patch_id === p.patch_id }"
            @click="openDetail(p.patch_id)"
            @keydown.enter="openDetail(p.patch_id)"
            @keydown.space.prevent="openDetail(p.patch_id)"
          >
            <div class="patch-card-top">
              <strong class="patch-card-title">{{ p.exam_title }}</strong>
              <div class="patch-card-flags">
                <span class="comm-badge neutral">{{ p.patch_kind_label || '试卷补丁' }}</span>
                <span class="comm-badge neutral">基于 {{ patchVersionLabel(p) }}</span>
                <span v-if="p.is_mine" class="comm-badge green">我上传的</span>
                <span v-if="p.applied_locally" class="comm-badge green">已应用</span>
                <span v-if="p.status === 'conflict'" class="comm-badge red">存在冲突</span>
              </div>
            </div>

            <div class="patch-card-bottom">
              <div class="patch-card-scope">
                <span class="patch-card-parts">{{ p.changed_part_labels.join('、') || '正文修改' }}</span>
                <span v-if="cleanNote(p)" class="patch-card-note">· {{ cleanNote(p) }}</span>
              </div>
              <span class="patch-card-usage">{{ p.adoption_count }} 人使用</span>
            </div>
          </article>
        </div>
      </div>

      <!-- 右侧：补丁真实内容轮播预览 -->
      <div class="comm-card patch-detail-pane">
        <Transition name="panel-fade" mode="out-in">
          <div v-if="!activeDetail" key="empty" class="patch-empty-detail muted small">
            点击左侧补丁卡片，在此浏览各模块覆盖后的完整试卷正文或答案解析。
          </div>
          <div v-else :key="activeDetail.patch_id" class="patch-detail-content">
          <div class="patch-detail-head">
            <div>
              <h2>
                {{ activeDetail.exam_title }}
                <span v-if="activeDetail.is_mine" class="comm-badge green" style="margin-left:6px;vertical-align:middle">我上传的</span>
              </h2>
              <p class="small muted" style="margin-top:4px">
                {{ activeDetail.patch_kind_label || '试卷补丁' }} · 基于 {{ patchVersionLabel(activeDetail) }} · {{ activeDetail.adoption_count }} 人使用
              </p>
            </div>
            <div class="community-actions">
              <button
                v-if="activeDetail.is_mine && activeDetail.status !== 'merged'"
                class="secondary-button"
                :disabled="busy || withdrawingId === activeDetail.patch_id"
                @click="withdrawUploaded(activeDetail)"
              >
                {{ withdrawingId === activeDetail.patch_id ? '撤回中…' : '撤回补丁' }}
              </button>
              <button v-if="activeDetail.applied_locally" class="secondary-button" :disabled="busy" @click="revert(activeDetail.patch_id)">撤销补丁恢复官方</button>
              <button
                class="primary-button"
                :disabled="busy || !activeDetail.can_apply || !activeDetail.changed_parts.length"
                @click="applyParts(activeDetail.changed_parts)"
              >
                <Icon name="check" />应用全部题型
              </button>
            </div>
          </div>

          <p v-if="cleanNote(activeDetail)" class="small patch-detail-note">修改说明：{{ cleanNote(activeDetail) }}</p>

          <!-- 模块轮播控制栏 -->
          <div v-if="currentSlide" class="patch-carousel-shell">
            <div class="patch-carousel-bar">
              <div class="patch-carousel-nav">
                <button
                  type="button"
                  class="patch-carousel-arrow"
                  :disabled="slides.length <= 1"
                  aria-label="上一个模块"
                  @click="prevSlide"
                >
                  ‹
                </button>
                <div class="patch-carousel-tabs" role="tablist" aria-label="补丁包含的模块">
                  <button
                    v-for="(s, idx) in slides"
                    :key="s.id"
                    type="button"
                    role="tab"
                    :aria-selected="slideIndex === idx"
                    class="patch-carousel-tab"
                    :class="{ active: slideIndex === idx }"
                    @click="slideIndex = idx"
                  >
                    {{ s.label }}
                  </button>
                </div>
                <button
                  type="button"
                  class="patch-carousel-arrow"
                  :disabled="slides.length <= 1"
                  aria-label="下一个模块"
                  @click="nextSlide"
                >
                  ›
                </button>
              </div>

              <div class="patch-carousel-tools">
                <button
                  type="button"
                  class="primary-button patch-diff-btn"
                  :disabled="busy || !activeDetail.can_apply"
                  @click="applyParts([currentSlide.part])"
                >
                  应用此题型
                </button>
                <button type="button" class="secondary-button patch-diff-btn" @click="openDiffModal(currentSlide)">
                  查看差异
                </button>
              </div>
            </div>

            <!-- 当前模块内容（复用 PatchSlideContent） -->
            <div class="patch-slide-viewport" :class="{ 'mod-answer-view': currentSlide.slide_kind === 'answer_unit' }">
              <PatchSlideContent :slide="currentSlide" variant="after" />
            </div>

            <!-- 底部轮播页码指示 -->
            <div v-if="slides.length > 1" class="patch-carousel-footer">
              <span class="small muted">第 {{ slideIndex + 1 }} / {{ slides.length }} 个模块 · {{ currentSlide.label }}</span>
              <div class="patch-carousel-dots">
                <button
                  v-for="(s, idx) in slides"
                  :key="`dot-${s.id}`"
                  type="button"
                  class="patch-carousel-dot"
                  :class="{ active: slideIndex === idx }"
                  :aria-label="`切换到 ${s.label}`"
                  @click="slideIndex = idx"
                />
              </div>
            </div>
          </div>

          <p v-else class="muted small" style="margin-top:14px">该补丁暂无可展示的模块内容。</p>
          </div>
        </Transition>
      </div>
    </div>

    <!-- 版本差异对比弹窗（基于该补丁所基于的官方版本） -->
    <Teleport to="body">
      <Transition name="pop-fade">
        <div v-if="diffModalSlide && activeDetail" class="patch-diff-backdrop" @click.self="closeDiffModal">
        <div class="patch-diff-modal" role="dialog" aria-modal="true" aria-labelledby="patch-diff-modal-title">
          <div class="patch-diff-modal-head">
            <div>
              <h2 id="patch-diff-modal-title">{{ activeDetail.exam_title }} · {{ diffModalSlide.label }} — 差异对比</h2>
              <p class="small muted">
                对比基准：该补丁所基于的官方版本（{{ patchVersionLabel(activeDetail) }}） vs 补丁覆盖内容
              </p>
            </div>
            <button type="button" class="secondary-button" @click="closeDiffModal">关闭</button>
          </div>
          <div class="patch-diff-modal-body patch-diff-compare-grid">
            <section class="patch-diff-col">
              <header class="patch-diff-col-head is-before">
                官方基准（{{ patchVersionLabel(activeDetail) }}）
              </header>
              <div class="patch-diff-col-scroll">
                <PatchSlideContent :slide="diffModalSlide" variant="before" />
              </div>
            </section>
            <section class="patch-diff-col">
              <header class="patch-diff-col-head is-after">
                补丁覆盖内容
              </header>
              <div class="patch-diff-col-scroll">
                <PatchSlideContent :slide="diffModalSlide" variant="after" />
              </div>
            </section>
          </div>
        </div>
        </div>
      </Transition>
    </Teleport>
  </section>
</template>

<style scoped>
.patch-filter-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.patch-filter-search {
  width: 240px;
}
.patch-filter-select {
  width: auto;
  min-width: 126px;
}
.patch-mine-toggle {
  border: 1px solid #cfd6c6;
  background: #fff;
  color: var(--ink);
  border-radius: 8px;
  padding: 7px 12px;
  font-size: 13px;
  cursor: pointer;
  transition: background-color 0.16s ease, border-color 0.16s ease, color 0.16s ease;
}
.patch-mine-toggle:hover {
  border-color: var(--green);
}
.patch-mine-toggle.active {
  background: #e8f3ec;
  border-color: var(--green);
  color: #1f5c43;
  font-weight: 600;
}
.patches-split {
  grid-template-columns: minmax(0, 4fr) minmax(0, 6fr);
}
.patch-list-pane {
  overflow: auto;
}
.patch-detail-pane {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}
.patch-empty-detail {
  padding: 20px 4px;
}
.patch-pane-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.patch-item-card {
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 12px 14px;
  background: #fafaf6;
  cursor: pointer;
  transition: border-color 0.16s ease, background-color 0.16s ease;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.patch-item-card:hover {
  border-color: #9cb5a4;
  background: #f5f9f6;
}
.patch-item-card:focus-visible {
  outline: 2px solid var(--green);
  outline-offset: 2px;
}
.patch-item-card.selected {
  border-color: var(--green);
  background: #eef6f0;
}
.patch-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.patch-card-title {
  font-size: 14px;
  color: var(--ink);
  line-height: 1.3;
}
.patch-card-flags {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.patch-card-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.patch-card-scope {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: 13px;
  color: var(--ink);
  min-width: 0;
}
.patch-card-parts {
  font-weight: 600;
  color: #1f5c43;
  flex-shrink: 0;
}
.patch-card-note {
  color: var(--muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.patch-card-usage {
  font-size: 12px;
  color: var(--muted);
  flex-shrink: 0;
}
.patch-detail-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 10px;
  flex-wrap: wrap;
  flex-shrink: 0;
}
.patch-detail-note {
  margin-top: 8px;
  padding: 7px 10px;
  border-radius: 8px;
  background: #f6f7f2;
  color: var(--ink);
  flex-shrink: 0;
}
.patch-carousel-shell {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: #fcfcfa;
  overflow: hidden;
}
.patch-carousel-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--line);
  background: #f4f6f0;
  flex-wrap: wrap;
  flex-shrink: 0;
}
.patch-carousel-nav {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.patch-carousel-arrow {
  width: 28px;
  height: 28px;
  border-radius: 6px;
  border: 1px solid #cfd6c6;
  background: #fff;
  color: var(--ink);
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.patch-carousel-arrow:disabled {
  opacity: 0.4;
  cursor: default;
}
.patch-carousel-tabs {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.patch-carousel-tab {
  border: 1px solid #d5dcd0;
  background: #fff;
  color: var(--muted);
  border-radius: 999px;
  padding: 4px 12px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}
.patch-carousel-tab.active {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.patch-carousel-tools {
  display: flex;
  align-items: center;
  gap: 10px;
}
.patch-part-check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--ink);
  cursor: pointer;
}
.patch-diff-btn {
  padding: 4px 10px;
  font-size: 12px;
}
.patch-slide-viewport {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 16px 20px;
  font-size: 15px;
  line-height: 1.7;
}
.patch-paper-viewport :deep(.preview-paper) {
  box-shadow: none;
  margin: 0;
  max-width: 100%;
}
.patch-carousel-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 7px 14px;
  border-top: 1px solid var(--line);
  background: #f6f7f2;
  flex-shrink: 0;
}
.patch-carousel-dots {
  display: flex;
  align-items: center;
  gap: 6px;
}
.patch-carousel-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  border: none;
  background: #cbd5cb;
  padding: 0;
  cursor: pointer;
}
.patch-carousel-dot.active {
  width: 18px;
  background: var(--green);
}
.patch-diff-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1200;
  background: rgba(15, 23, 20, 0.48);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}
.patch-diff-modal {
  width: min(1560px, 98vw);
  height: min(92vh, 960px);
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 14px;
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.22);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.patch-diff-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--line);
  background: #f6f7f2;
  flex-shrink: 0;
}
.patch-diff-modal-head h2 {
  font-size: 17px;
  color: var(--ink);
}
.patch-diff-modal-body {
  flex: 1;
  min-height: 0;
  padding: 14px 18px;
  overflow: hidden;
}
.patch-diff-compare-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.patch-diff-col {
  border: 1px solid var(--line);
  border-radius: 10px;
  background: #fff;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}
.patch-diff-col-head {
  padding: 9px 14px;
  font-size: 13px;
  font-weight: 600;
  border-bottom: 1px solid var(--line);
  flex-shrink: 0;
}
.patch-diff-col-head.is-before {
  background: #fdf2f2;
  color: #8b2020;
}
.patch-diff-col-head.is-after {
  background: #eef6f0;
  color: #1f5c43;
}
.patch-diff-col-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 16px 20px;
  font-size: 15px;
  line-height: 1.7;
}
@media (max-width: 900px) {
  .patches-split,
  .patch-diff-compare-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 768px) {
  .patch-filter-search {
    width: 100%;
  }
}
</style>

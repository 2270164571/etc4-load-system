<script setup lang="ts">
import { computed, ref, watch, onMounted, onBeforeUnmount } from 'vue'
import type { CommunityPatchDetail, CommunityPatchItem, PatchContentSlide } from '../../../../../api/community-types'
import type { Part } from '../../../../../api/types'
import Icon from '../../../../../components/Icon.vue'
import PatchSlideContent from '../../components/PatchSlideContent.vue'
import {
  cleanPatchNote,
  patchVersionLabel,
} from '../../../../../utils/patchFormat'

const props = defineProps<{
  mode?: 'exam' | 'answer'
  examTitle: string
  partLabel: string
  activePart: Part
  activeUnitId?: string
  patches: CommunityPatchItem[]
  activeDetail: CommunityPatchDetail | null
  loading: boolean
  detailLoading: boolean
  busy: boolean
  error: string
  notice: string
}>()

defineEmits<{
  refresh: []
  select: [patchId: string]
  apply: [patchId: string]
  revert: [patchId: string]
  close: []
}>()

const isAnswerMode = computed(() => props.mode === 'answer')
const diffModalSlide = ref<PatchContentSlide | null>(null)

const matchedSlide = computed<PatchContentSlide | null>(() => {
  const slides = props.activeDetail?.slides || []
  if (!slides.length) return null
  if (isAnswerMode.value && props.activeUnitId) {
    return slides.find(s => s.id === props.activeUnitId) || slides.find(s => s.part === props.activePart) || slides[0]
  }
  return slides.find(s => s.part === props.activePart) || slides[0]
})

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

watch(
  () => [props.activeDetail?.patch_id, props.activePart, props.activeUnitId],
  () => {
    diffModalSlide.value = null
  },
)

onMounted(() => {
  window.addEventListener('keydown', handleKeydown)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleKeydown)
})
</script>

<template>
  <div class="part-patches-panel">
    <div class="part-patches-head">
      <div>
        <h3>{{ partLabel }} · {{ isAnswerMode ? '答案补丁' : '社区补丁' }}（{{ patches.length }}）</h3>
        <p class="muted small">{{ examTitle }}</p>
      </div>
      <div class="part-patches-head-actions">
        <button type="button" class="secondary-button" :disabled="loading || busy" @click="$emit('refresh')">
          <Icon name="refresh" />刷新
        </button>
        <button type="button" class="text-button" @click="$emit('close')">关闭</button>
      </div>
    </div>

    <div v-if="loading && !patches.length" class="override-proof-empty">
      <span class="spinner"></span>
      <p>正在加载{{ isAnswerMode ? '该单元的答案补丁' : '该板块的社区补丁' }}…</p>
    </div>

    <div v-else-if="!patches.length" class="override-proof-empty">
      <Icon name="layers" />
      <strong>{{ isAnswerMode ? '当前单元暂无答案补丁' : '当前板块暂无社区补丁' }}</strong>
      <p>可先前往「版本同步」拉取最新社区快照，或在「社区补丁」页面查看整卷补丁。</p>
    </div>

    <div v-else class="part-patches-list">
      <article
        v-for="patch in patches"
        :key="patch.patch_id"
        class="part-patch-card"
        :class="{ active: activeDetail?.patch_id === patch.patch_id }"
      >
        <button type="button" class="part-patch-summary" @click="$emit('select', patch.patch_id)">
          <div class="part-patch-top">
            <span class="part-patch-id">{{ patch.patch_kind_label || (isAnswerMode ? '答案补丁' : '试卷补丁') }}</span>
            <div class="part-patch-badges">
              <span class="comm-badge neutral">基于 {{ patchVersionLabel(patch) }}</span>
              <span v-if="patch.is_mine" class="comm-badge green">我上传的</span>
              <span v-if="patch.applied_locally" class="comm-badge green">已应用</span>
              <span v-if="patch.status === 'conflict'" class="comm-badge red">存在冲突</span>
            </div>
          </div>
          <div class="part-patch-bottom">
            <div class="part-patch-scope">
              <span class="part-patch-parts">{{ patch.changed_part_labels.join('、') || partLabel }}</span>
              <span v-if="cleanPatchNote(patch)" class="part-patch-note">· {{ cleanPatchNote(patch) }}</span>
            </div>
            <span class="part-patch-usage">{{ patch.adoption_count }} 人使用</span>
          </div>
        </button>

        <div v-if="activeDetail?.patch_id === patch.patch_id" class="part-patch-detail">
          <div v-if="detailLoading" class="small muted">正在加载补丁内容…</div>
          <template v-else>
            <div class="part-patch-actions">
              <button
                v-if="matchedSlide"
                type="button"
                class="secondary-button"
                @click="openDiffModal(matchedSlide)"
              >
                查看差异
              </button>
              <button
                v-if="activeDetail.applied_locally"
                type="button"
                class="secondary-button"
                :disabled="busy"
                @click="$emit('revert', activeDetail.patch_id)"
              >
                撤销补丁恢复官方
              </button>
              <button
                type="button"
                class="primary-button"
                :disabled="busy || !activeDetail.can_apply"
                @click="$emit('apply', activeDetail.patch_id)"
              >
                <Icon name="check" />{{ isAnswerMode ? '应用到当前题型' : '应用到当前板块' }}
              </button>
            </div>

            <div v-if="matchedSlide" class="part-patch-content-box">
              <PatchSlideContent :slide="matchedSlide" variant="after" />
            </div>
          </template>
        </div>
      </article>
    </div>

    <!-- 左右并排完整渲染对比弹窗 -->
    <Teleport to="body">
      <div v-if="diffModalSlide && activeDetail" class="part-diff-backdrop" @click.self="closeDiffModal">
        <div class="part-diff-modal" role="dialog" aria-modal="true" aria-labelledby="part-diff-modal-title">
          <div class="part-diff-modal-head">
            <div>
              <h2 id="part-diff-modal-title">{{ activeDetail.exam_title }} · {{ diffModalSlide.label }} — 差异对比</h2>
              <p class="small muted">
                对比基准：该补丁所基于的官方版本（{{ patchVersionLabel(activeDetail) }}） vs 补丁覆盖内容
              </p>
            </div>
            <button type="button" class="secondary-button" @click="closeDiffModal">关闭</button>
          </div>
          <div class="part-diff-modal-body part-diff-compare-grid">
            <section class="part-diff-col">
              <header class="part-diff-col-head is-before">
                官方基准（{{ patchVersionLabel(activeDetail) }}）
              </header>
              <div class="part-diff-col-scroll">
                <PatchSlideContent :slide="diffModalSlide" variant="before" />
              </div>
            </section>
            <section class="part-diff-col">
              <header class="part-diff-col-head is-after">
                补丁覆盖内容
              </header>
              <div class="part-diff-col-scroll">
                <PatchSlideContent :slide="diffModalSlide" variant="after" />
              </div>
            </section>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.part-patches-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px 16px;
  overflow-y: auto;
  height: 100%;
  box-sizing: border-box;
}
.part-patches-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--line);
}
.part-patches-head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}
.part-patches-head p {
  margin: 4px 0 0;
}
.part-patches-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.part-patches-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.part-patch-card {
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--paper);
  overflow: hidden;
}
.part-patch-card.active {
  border-color: var(--green);
}
.part-patch-summary {
  width: 100%;
  text-align: left;
  border: 0;
  background: transparent;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  cursor: pointer;
}
.part-patch-summary:hover {
  background: #f5f9f6;
}
.part-patch-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.part-patch-id {
  font-weight: 600;
  font-size: 13px;
  color: var(--ink);
}
.part-patch-badges {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.part-patch-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.part-patch-scope {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: 12px;
  min-width: 0;
}
.part-patch-parts {
  font-weight: 600;
  color: #1f5c43;
  flex-shrink: 0;
}
.part-patch-note {
  color: var(--muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.part-patch-usage {
  font-size: 11px;
  color: var(--muted);
  flex-shrink: 0;
}
.part-patch-detail {
  border-top: 1px solid var(--line);
  padding: 12px;
  background: #fcfcfa;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.part-patch-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}
.part-patch-content-box {
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #fff;
  padding: 14px 16px;
  max-height: 500px;
  overflow: auto;
  font-size: 15px;
  line-height: 1.7;
}
.comm-badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}
.comm-badge.green {
  background: #e8f3ec;
  color: #1f5c43;
}
.comm-badge.red {
  background: #fdecec;
  color: #a12c2c;
}
.comm-badge.neutral {
  background: #eff2eb;
  color: #4d5f56;
}
.part-diff-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1200;
  background: rgba(15, 23, 20, 0.48);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}
.part-diff-modal {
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
.part-diff-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--line);
  background: #f6f7f2;
  flex-shrink: 0;
}
.part-diff-modal-head h2 {
  margin: 0;
  font-size: 17px;
  color: var(--ink);
}
.part-diff-modal-head p {
  margin: 4px 0 0;
}
.part-diff-modal-body {
  flex: 1;
  min-height: 0;
  padding: 14px 18px;
  overflow: hidden;
}
.part-diff-compare-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.part-diff-col {
  border: 1px solid var(--line);
  border-radius: 10px;
  background: #fff;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}
.part-diff-col-head {
  padding: 9px 14px;
  font-size: 13px;
  font-weight: 600;
  border-bottom: 1px solid var(--line);
  flex-shrink: 0;
}
.part-diff-col-head.is-before {
  background: #fdf2f2;
  color: #8b2020;
}
.part-diff-col-head.is-after {
  background: #eef6f0;
  color: #1f5c43;
}
.part-diff-col-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 16px 20px;
  font-size: 15px;
  line-height: 1.7;
}
@media (max-width: 900px) {
  .part-diff-compare-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>

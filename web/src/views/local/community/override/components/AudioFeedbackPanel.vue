<script setup lang="ts">
import { ref, computed, watch, onMounted, useId } from 'vue'
import { RouterLink } from 'vue-router'
import type { FeedbackSubtypeDef, MyFeedbackItem, SimilarFeedback } from '../../../../../api/community-types'
import { communityApi } from '../../../../../api/modules/community'
import { showError, showSuccess } from '../../../../../composables/useFeedbackPopup'
import Icon from '../../../../../components/Icon.vue'
import '../styles/content-feedback.css'

const FALLBACK_AUDIO_SUBTYPES: FeedbackSubtypeDef[] = [
  { code: 'AUDIO_UNPLAYABLE', label: '音频缺失或无法播放', description: '未关联音频、加载失败或格式异常无法解码', require_note: false },
  { code: 'AUDIO_MISMATCH', label: '音频与试题不匹配', description: '音频内容属于其他年份、级别或套卷', require_note: false },
  { code: 'AUDIO_TRUNCATED', label: '音频截断或漏录', description: '结尾缺失或中间跳过某段对话/篇章', require_note: false },
  { code: 'AUDIO_QUALITY_DEFECT', label: '音质异常（杂音 / 静音 / 爆音）', description: '长时间无声、严重电流声、音量过低或卡顿', require_note: false },
  { code: 'AUDIO_OTHER', label: '其他音频问题', description: '以上未涵盖的音频问题', require_note: true },
]

const props = defineProps<{
  examId: string
  examTitle: string
  examVersion: string
  hasAudio: boolean
  currentTimeSec: number
}>()

const emit = defineEmits<{ cancel: []; close: [] }>()

const uid = useId()
const timeId = `${uid}-time`
const descId = `${uid}-desc`

const subtypes = ref<FeedbackSubtypeDef[]>(FALLBACK_AUDIO_SUBTYPES)
const similar = ref<SimilarFeedback[]>([])
const subtypeCode = ref('AUDIO_QUALITY_DEFECT')
const timestampSec = ref<number | null>(null)
const description = ref('')
const capturePulse = ref(false)
const touched = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const submittedTicket = ref<MyFeedbackItem | null>(null)

watch(error, msg => {
  if (!msg) return
  showError('音频报错提示', msg)
  error.value = ''
})

watch(notice, msg => {
  if (!msg) return
  if (!submittedTicket.value) showSuccess('操作提示', msg)
  notice.value = ''
})

function fmtSec(sec: number | null): string {
  if (sec === null || !Number.isFinite(sec) || sec < 0) return ''
  const s = Math.floor(sec)
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

const activeSubtype = computed(() => subtypes.value.find(s => s.code === subtypeCode.value) || subtypes.value[0])
const requiresDescription = computed(() => Boolean(activeSubtype.value?.require_note))

const validationError = computed(() => {
  if (!subtypeCode.value) return '请选择听力音频问题分类'
  if (timestampSec.value !== null && (!Number.isFinite(timestampSec.value) || timestampSec.value < 0)) {
    return '时间点秒数必须大于等于 0'
  }
  if (requiresDescription.value && !description.value.trim()) {
    return `选择「${activeSubtype.value?.label || '其他音频问题'}」时必须填写补充说明`
  }
  return ''
})

const canSubmit = computed(() => !busy.value && !validationError.value)

function captureCurrentTime() {
  timestampSec.value = Math.max(0, Math.floor(props.currentTimeSec || 0))
  notice.value = `已抓取当前播放进度：${fmtSec(timestampSec.value)}（${timestampSec.value} 秒）`
  capturePulse.value = true
  setTimeout(() => { capturePulse.value = false }, 900)
}

async function loadMeta() {
  try {
    const tax = await communityApi.feedbackTaxonomy()
    if (tax.categories?.audio?.subtypes?.length) subtypes.value = tax.categories.audio.subtypes
  } catch { /* fallback */ }
}

async function loadSimilar() {
  if (!props.examId) return
  try {
    similar.value = (await communityApi.similarFeedback(props.examId, 'audio')).items
  } catch {
    similar.value = []
  }
}

async function upvote(ticketId: string) {
  error.value = ''; notice.value = ''
  try {
    const res = await communityApi.upvoteFeedback(ticketId)
    notice.value = res.message
    await loadSimilar()
  } catch (e) {
    error.value = (e as Error).message
  }
}

function resetForm() {
  subtypeCode.value = props.hasAudio ? 'AUDIO_QUALITY_DEFECT' : 'AUDIO_UNPLAYABLE'
  timestampSec.value = null
  description.value = ''
  touched.value = false
  error.value = ''
  notice.value = ''
  submittedTicket.value = null
}

function handleCancel() {
  resetForm()
  emit('cancel')
}

async function submit() {
  touched.value = true
  if (validationError.value) { error.value = validationError.value; return }
  busy.value = true; error.value = ''; notice.value = ''
  try {
    const details: Record<string, unknown> = { part_key: 'listening', description: description.value.trim() }
    if (timestampSec.value !== null) details.timestamp_sec = Math.floor(timestampSec.value)
    const created = await communityApi.submitFeedback({
      exam_id: props.examId,
      category: 'audio',
      subtype_code: subtypeCode.value,
      details,
    })
    submittedTicket.value = created
    notice.value = `已提交听力音频报错工单（${created.id}）`
    timestampSec.value = null; description.value = ''; touched.value = false
    void loadSimilar()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

watch(() => props.examId, () => { resetForm(); void loadSimilar() })
onMounted(() => {
  if (!props.hasAudio) subtypeCode.value = 'AUDIO_UNPLAYABLE'
  void loadMeta()
  void loadSimilar()
})
</script>

<template>
  <section class="cfp-shell" aria-label="听力音频报错表单">
    <div class="cfp-body">
      <div class="cfp-context">
        <div class="cfp-context-main">
          <div class="cfp-context-pills">
            <span class="cfp-category-pill"><Icon name="headphones" />听力音频报错</span>
          </div>
          <span class="cfp-version-pill">{{ examVersion }}</span>
        </div>
        <p class="cfp-context-title">{{ examTitle }}</p>
      </div>

      <div v-if="submittedTicket" class="cfp-success-card" role="status">
        <div class="cfp-success-head">
          <span class="cfp-success-icon"><Icon name="check" /></span>
          <div>
            <strong>听力音频报错工单已提交</strong>
            <div class="cfp-ticket-list">
              <p>
                <span class="cfp-ticket-cat">{{ submittedTicket.category_label }}</span>
                <code>{{ submittedTicket.id }}</code>
                <span>{{ submittedTicket.subtype }}</span>
              </p>
            </div>
          </div>
        </div>
        <div class="cfp-success-actions">
          <button type="button" class="primary-button" @click="resetForm">继续上报另一处</button>
          <RouterLink class="secondary-button" to="/feedback">前往「我的报错」</RouterLink>
          <button type="button" class="text-button" @click="emit('close')">返回试题对照</button>
        </div>
      </div>

      <div v-if="similar.length" class="cfp-similar">
        <div class="cfp-similar-head"><Icon name="alert" /><strong>该试卷已有 {{ similar.length }} 条待处理音频报错，可直接附议</strong></div>
        <div class="cfp-similar-list">
          <div v-for="item in similar" :key="item.id" class="cfp-similar-row">
            <div class="cfp-similar-copy">
              <span class="cfp-similar-sub">{{ item.subtype }}</span>
              <p>{{ item.summary || item.id }}</p>
            </div>
            <button type="button" class="secondary-button cfp-upvote-btn" :disabled="item.upvoted_by_me || busy" @click="upvote(item.id)">
              {{ item.upvoted_by_me ? `已附议 (${item.upvotes})` : `+1 附议 (${item.upvotes})` }}
            </button>
          </div>
        </div>
      </div>

      <form class="cfp-form" @submit.prevent="submit">
        <fieldset class="cfp-section">
          <legend class="cfp-section-title">1. 音频问题分类<span class="cfp-req">必选</span></legend>
          <div class="cfp-subtype-grid" role="radiogroup" aria-label="听力音频问题分类">
            <button
              v-for="sub in subtypes"
              :key="sub.code"
              type="button"
              role="radio"
              class="cfp-subtype-chip"
              :class="{ active: subtypeCode === sub.code }"
              :aria-checked="subtypeCode === sub.code"
              @click="subtypeCode = sub.code"
            >
              <span class="cfp-radio-dot" aria-hidden="true"></span>
              <span class="cfp-subtype-label">{{ sub.label }}</span>
            </button>
          </div>
          <p v-if="activeSubtype" class="cfp-subtype-desc">{{ activeSubtype.description }}</p>
        </fieldset>

        <fieldset class="cfp-section">
          <legend class="cfp-section-title">2. 异常时间点定位</legend>
          <div class="cfp-capture-card" :class="{ 'is-filled': timestampSec !== null, 'is-pulsing': capturePulse }">
            <div class="cfp-capture-head">
              <label :for="timeId"><Icon name="headphones" /><span>出错时间点（秒）</span></label>
              <div class="cfp-capture-meta">
                <span v-if="timestampSec !== null" class="cfp-anchor-pill">{{ fmtSec(timestampSec) }}</span>
                <button v-if="hasAudio" type="button" class="secondary-button cfp-upvote-btn" @click="captureCurrentTime">
                  抓取当前进度（{{ fmtSec(currentTimeSec) || '00:00' }}）
                </button>
                <button v-if="timestampSec !== null" type="button" class="text-button" @click="timestampSec = null">清空</button>
              </div>
            </div>
            <input
              :id="timeId"
              type="number"
              min="0"
              :value="timestampSec ?? ''"
              placeholder="点击上方按钮抓取播放时间点，或直接输入秒数（如 245）"
              @input="timestampSec = ($event.target as HTMLInputElement).value.trim() ? Number(($event.target as HTMLInputElement).value) : null"
            />
          </div>
        </fieldset>

        <fieldset class="cfp-section">
          <legend class="cfp-section-title">3. 补充说明</legend>
          <div class="cfp-field">
            <label :for="descId">问题描述<span v-if="requiresDescription" class="cfp-req">必填</span><span v-else class="cfp-opt">选填</span></label>
            <textarea :id="descId" v-model="description" rows="3" placeholder="例如：第 12 题后出现约 8 秒杂音，或音频属于第 2 套" @blur="touched = true" />
          </div>
          <p v-if="touched && validationError" class="cfp-inline-validation" role="alert"><Icon name="alert" /><span>{{ validationError }}</span></p>
        </fieldset>
      </form>
    </div>

    <footer class="cfp-footer">
      <div class="cfp-footer-actions">
        <button type="button" class="secondary-button cfp-cancel-btn" :disabled="busy" @click="handleCancel"><Icon name="close" />取消报错</button>
        <button type="button" class="primary-button cfp-submit-btn" :disabled="!canSubmit" @click="submit">
          <span v-if="busy" class="spinner cfp-spinner"></span>
          <Icon v-else name="flag" />
          {{ busy ? '正在提交…' : '提交音频报错' }}
        </button>
      </div>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, useId } from 'vue'
import { RouterLink } from 'vue-router'
import type { FeedbackSubtypeDef, MyFeedbackItem, SimilarFeedback } from '../../../../../api/community-types'
import { communityApi } from '../../../../../api/modules/community'
import { showError, showSuccess } from '../../../../../composables/useFeedbackPopup'
import Icon from '../../../../../components/Icon.vue'
import '../styles/content-feedback.css'

const FALLBACK_META_SUBTYPES: FeedbackSubtypeDef[] = [
  { code: 'META_IDENTITY_ERROR', label: '级别 / 年份 / 月份 / 套号有误', description: '试卷基础标识信息标注错误', require_note: false },
  { code: 'META_DUPLICATE_EXAM', label: '试卷重复收录', description: '与题库中另一套试卷实质重复', require_note: false },
  { code: 'META_OTHER', label: '其他元信息问题', description: '标题或索引归类异常', require_note: true },
]

const META_FIELDS: { key: string; label: string }[] = [
  { key: 'title', label: '试卷标题' },
  { key: 'level', label: '考试级别（四级 / 六级）' },
  { key: 'year', label: '年份' },
  { key: 'month', label: '月份' },
  { key: 'set_number', label: '套号' },
  { key: 'duplicate', label: '重复收录' },
]

const props = defineProps<{
  examId: string
  examTitle: string
  examVersion: string
}>()

const emit = defineEmits<{ cancel: []; close: [] }>()

const uid = useId()
const fieldId = `${uid}-field`
const descId = `${uid}-desc`

const subtypes = ref<FeedbackSubtypeDef[]>(FALLBACK_META_SUBTYPES)
const similar = ref<SimilarFeedback[]>([])
const subtypeCode = ref('META_IDENTITY_ERROR')
const partKey = ref('title')
const description = ref('')
const touched = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const submittedTicket = ref<MyFeedbackItem | null>(null)

watch(error, msg => {
  if (!msg) return
  showError('元信息报错提示', msg)
  error.value = ''
})

watch(notice, msg => {
  if (!msg) return
  if (!submittedTicket.value) showSuccess('操作提示', msg)
  notice.value = ''
})

const activeSubtype = computed(() => subtypes.value.find(s => s.code === subtypeCode.value) || subtypes.value[0])
const validationError = computed(() => {
  if (!subtypeCode.value) return '请选择元信息问题分类'
  if (!description.value.trim()) return '试卷元信息报错必须填写问题描述'
  return ''
})
const canSubmit = computed(() => !busy.value && !validationError.value)

async function loadMeta() {
  try {
    const tax = await communityApi.feedbackTaxonomy()
    if (tax.categories?.metadata?.subtypes?.length) subtypes.value = tax.categories.metadata.subtypes
  } catch { /* fallback */ }
}

async function loadSimilar() {
  if (!props.examId) return
  try {
    similar.value = (await communityApi.similarFeedback(props.examId, 'metadata')).items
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
  subtypeCode.value = subtypes.value[0]?.code || 'META_IDENTITY_ERROR'
  partKey.value = 'title'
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
    const created = await communityApi.submitFeedback({
      exam_id: props.examId,
      category: 'metadata',
      subtype_code: subtypeCode.value,
      details: { part_key: partKey.value, description: description.value.trim() },
    })
    submittedTicket.value = created
    notice.value = `已提交元信息报错工单（${created.id}）`
    description.value = ''; touched.value = false
    void loadSimilar()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

watch(() => props.examId, () => { resetForm(); void loadSimilar() })
onMounted(() => { void loadMeta(); void loadSimilar() })
</script>

<template>
  <section class="cfp-shell" aria-label="试卷元信息报错表单">
    <div class="cfp-body">
      <div class="cfp-context">
        <div class="cfp-context-main">
          <div class="cfp-context-pills">
            <span class="cfp-category-pill"><Icon name="flag" />试卷元信息报错</span>
          </div>
          <span class="cfp-version-pill">{{ examVersion }}</span>
        </div>
        <p class="cfp-context-title">{{ examTitle }}（{{ examId }}）</p>
      </div>

      <div v-if="submittedTicket" class="cfp-success-card" role="status">
        <div class="cfp-success-head">
          <span class="cfp-success-icon"><Icon name="check" /></span>
          <div>
            <strong>试卷元信息报错工单已提交</strong>
            <div class="cfp-ticket-list">
              <p><span class="cfp-ticket-cat">{{ submittedTicket.category_label }}</span><code>{{ submittedTicket.id }}</code><span>{{ submittedTicket.subtype }}</span></p>
            </div>
          </div>
        </div>
        <div class="cfp-success-actions">
          <button type="button" class="primary-button" @click="resetForm">继续上报</button>
          <RouterLink class="secondary-button" to="/feedback">前往「我的报错」</RouterLink>
          <button type="button" class="text-button" @click="emit('close')">返回原卷对照</button>
        </div>
      </div>

      <div v-if="similar.length" class="cfp-similar">
        <div class="cfp-similar-head"><Icon name="alert" /><strong>已有 {{ similar.length }} 条待处理元信息报错，可直接附议</strong></div>
        <div class="cfp-similar-list">
          <div v-for="item in similar" :key="item.id" class="cfp-similar-row">
            <div class="cfp-similar-copy">
              <span class="cfp-similar-sub">{{ item.part_label ? `${item.part_label} · ` : '' }}{{ item.subtype }}</span>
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
          <legend class="cfp-section-title">1. 问题分类<span class="cfp-req">必选</span></legend>
          <div class="cfp-subtype-grid" role="radiogroup" aria-label="试卷元信息问题分类">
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
          <legend class="cfp-section-title">2. 异常字段与说明</legend>
          <div class="cfp-field">
            <label :for="fieldId">异常字段</label>
            <select :id="fieldId" v-model="partKey">
              <option v-for="f in META_FIELDS" :key="f.key" :value="f.key">{{ f.label }}</option>
            </select>
          </div>
          <div class="cfp-field">
            <label :for="descId">问题描述<span class="cfp-req">必填</span></label>
            <textarea :id="descId" v-model="description" rows="4" placeholder="请说明正确的年份、月份、级别、套号或重复试卷编号" @blur="touched = true" />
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
          {{ busy ? '正在提交…' : '提交元信息报错' }}
        </button>
      </div>
    </footer>
  </section>
</template>

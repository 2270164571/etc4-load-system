<script setup lang="ts">
import { ref, computed, watch, onMounted, onActivated } from 'vue'
import { useRoute } from 'vue-router'
import type { MySubmissionItem, SubmissionPrecheck, SubmissionTaxonomy } from '../../../api/community-types'
import { communityApi } from '../../../api/modules/community'
import { showConfirm, showError, showSuccess } from '../../../composables/useFeedbackPopup'
import { useWorkbenchContext } from '../workbench/composables/useWorkbench'
import Icon from '../../../components/Icon.vue'
import { formatTime } from '../../../utils/format'
import './styles/community.css'

const route = useRoute()
const { exams } = useWorkbenchContext()
const activeTab = ref<'submit' | 'mine'>('submit')
const taxonomy = ref<SubmissionTaxonomy | null>(null)
const myItems = ref<MySubmissionItem[]>([])
const mineFilter = ref<'all' | 'pending' | 'accepted' | 'rejected'>('all')

const scenario = ref<'supplement' | 'replace' | 'new_exam'>('supplement')
const submissionType = ref('exam_pdf')
const examId = ref('')
const examLevelFilter = ref<'all' | 'cet4' | 'cet6'>('all')
const examYearFilter = ref<number | 'all'>('all')
const examQuery = ref('')
const level = ref<'cet4' | 'cet6'>('cet4')
const year = ref(2025)
const month = ref(6)
const setNumber = ref(1)
const useLocalSource = ref(false)
const fileObj = ref<File | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)
const dragOver = ref(false)
const prechecking = ref(false)
const precheckResult = ref<SubmissionPrecheck | null>(null)
const note = ref('')
const busy = ref(false)
const refreshingMine = ref(false)
const syncingMine = ref(false)
const withdrawingId = ref<string | null>(null)

const REPLACE_ALLOWED_TYPES = ['exam_pdf', 'answer_pdf', 'audio'] as const

const scenarioOptions = [
  { value: 'supplement' as const, title: '已有试卷补缺', desc: '为题库已有试卷补充缺失的 PDF、音频或答案' },
  { value: 'replace' as const, title: '已有试卷替换纠错', desc: '替换清晰度更高或修正错误后的原卷 PDF、答案解析 PDF 或听力音频' },
  { value: 'new_exam' as const, title: '贡献新试卷', desc: '提交题库尚未收录的年份或套号真题' },
]

const availableSubmissionTypes = computed(() => {
  const all = taxonomy.value?.submission_types || {}
  if (scenario.value !== 'replace') return all
  const filtered: typeof all = {}
  for (const key of REPLACE_ALLOWED_TYPES) {
    if (all[key]) filtered[key] = all[key]
  }
  return filtered
})

const availableExamYears = computed(() =>
  [...new Set(exams.value.filter(e => examLevelFilter.value === 'all' || e.level === examLevelFilter.value).map(e => e.year))].sort(
    (a, b) => b - a,
  ),
)

const filteredExams = computed(() => {
  const q = examQuery.value.trim().replace(/\s+/g, '').toLowerCase()
  return exams.value.filter(e => {
    if (examLevelFilter.value !== 'all' && e.level !== examLevelFilter.value) return false
    if (examYearFilter.value !== 'all' && e.year !== examYearFilter.value) return false
    if (!q) return true
    const haystack = `${e.title}${e.id}${e.year}年${e.month}月第${e.set_number}套`.replace(/\s+/g, '').toLowerCase()
    return haystack.includes(q)
  })
})

const hasExamFilter = computed(
  () => examLevelFilter.value !== 'all' || examYearFilter.value !== 'all' || examQuery.value.trim() !== '',
)

function clearExamFilters() {
  examLevelFilter.value = 'all'
  examYearFilter.value = 'all'
  examQuery.value = ''
}

const selectedExam = computed(() => exams.value.find(e => e.id === examId.value))
const currentTypeDef = computed(() => taxonomy.value?.submission_types[submissionType.value])
const allowedExtensions = computed(() => currentTypeDef.value?.extensions || [])
const canUseLocalSource = computed(
  () => scenario.value !== 'new_exam' && (submissionType.value === 'exam_patch' || submissionType.value === 'answer_json'),
)
const effectiveUseLocal = computed(() => canUseLocalSource.value && useLocalSource.value)
const missingLocalPatch = computed(
  () => effectiveUseLocal.value && submissionType.value === 'exam_patch' && !selectedExam.value?.local_modified,
)
const newExamId = computed(() => `${level.value}-${year.value}-${String(month.value).padStart(2, '0')}-${setNumber.value}`)
const newExamAlreadyExists = computed(
  () => scenario.value === 'new_exam' && exams.value.some(e => e.id === newExamId.value),
)

const supplementMissingError = computed(() => {
  if (scenario.value !== 'supplement' || !selectedExam.value) return ''
  const ex = selectedExam.value
  if (submissionType.value === 'exam_pdf' && ex.has_exam_pdf) {
    return '该试卷已有原卷 PDF，无需补缺（如需替换清晰版本请切换为「已有试卷替换纠错」）。'
  }
  if (submissionType.value === 'answer_pdf' && ex.has_answer_pdf) {
    return '该试卷已有答案解析 PDF，无需补缺（如需替换清晰版本请切换为「已有试卷替换纠错」）。'
  }
  if (submissionType.value === 'audio' && ex.audio) {
    return '该试卷已有听力音频，无需补缺（如需替换音频请切换为「已有试卷替换纠错」）。'
  }
  if (submissionType.value === 'exam_patch') {
    const partVals = Object.values(ex.parts || {})
    if (partVals.length >= 6 && partVals.every(p => p?.available)) {
      return '该试卷正文与题目 6 个模块均已完整，无需补缺（如需修正内容请前往「报错纠错」或发布社区补丁）。'
    }
  }
  return ''
})

const canSubmit = computed(() => {
  if (busy.value || prechecking.value) return false
  if (newExamAlreadyExists.value) return false
  if (supplementMissingError.value) return false
  if (scenario.value !== 'new_exam' && !examId.value) return false
  if (effectiveUseLocal.value) return !missingLocalPatch.value
  if (!fileObj.value) return false
  if (precheckResult.value && !precheckResult.value.ok) return false
  return true
})

const submitHint = computed(() => {
  if (newExamAlreadyExists.value) {
    return `题库已收录 ${newExamId.value}，请切换为「已有试卷补缺」或「已有试卷替换纠错」`
  }
  if (supplementMissingError.value) return supplementMissingError.value
  if (scenario.value !== 'new_exam' && !examId.value) return '请先选择目标试卷'
  if (effectiveUseLocal.value) {
    if (missingLocalPatch.value) return '该试卷暂无本地修订记录，请先在「本地修订」保存修改或改用文件上传'
    return '将直接打包本机数据提交至隔离审核队列'
  }
  if (!fileObj.value) return '请先选择或拖拽需要上传的资料文件'
  if (prechecking.value) return '正在执行格式、大小与 SHA256 去重校验…'
  if (precheckResult.value && !precheckResult.value.ok) return '请先修正前置校验提示的问题'
  return '校验通过，可提交至隔离待审核队列'
})

const mineCounts = computed(() => ({
  all: myItems.value.length,
  pending: myItems.value.filter(i => i.status !== 'accepted' && i.status !== 'rejected').length,
  accepted: myItems.value.filter(i => i.status === 'accepted').length,
  rejected: myItems.value.filter(i => i.status === 'rejected').length,
}))

const filteredMyItems = computed(() => {
  if (mineFilter.value === 'all') return myItems.value
  if (mineFilter.value === 'accepted') return myItems.value.filter(i => i.status === 'accepted')
  if (mineFilter.value === 'rejected') return myItems.value.filter(i => i.status === 'rejected')
  return myItems.value.filter(i => i.status !== 'accepted' && i.status !== 'rejected')
})

function formatBytes(bytes: number | undefined): string {
  if (!bytes || bytes <= 0) return '0 B'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

async function sha256File(file: File): Promise<string | undefined> {
  if (!window.crypto?.subtle) return undefined
  const buf = await file.arrayBuffer()
  const hash = await window.crypto.subtle.digest('SHA-256', buf)
  return [...new Uint8Array(hash)].map(b => b.toString(16).padStart(2, '0')).join('')
}

async function runPrecheck(file: File) {
  prechecking.value = true
  precheckResult.value = null
  try {
    const sha256 = await sha256File(file)
    const res = await communityApi.precheckSubmission({
      submission_type: submissionType.value,
      scenario: scenario.value,
      filename: file.name,
      size: file.size,
      sha256,
      exam_id: scenario.value === 'new_exam' ? undefined : examId.value,
      level: scenario.value === 'new_exam' ? level.value : undefined,
      year: scenario.value === 'new_exam' ? year.value : undefined,
      month: scenario.value === 'new_exam' ? month.value : undefined,
      set_number: scenario.value === 'new_exam' ? setNumber.value : undefined,
    })
    if (fileObj.value === file) precheckResult.value = res
  } catch (e) {
    showError('前置校验失败', (e as Error).message)
  } finally {
    prechecking.value = false
  }
}

function selectFile(file: File | null) {
  fileObj.value = file
  precheckResult.value = null
  if (file) void runPrecheck(file)
}

function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  selectFile(input.files?.[0] || null)
}

function onDropFile(event: DragEvent) {
  dragOver.value = false
  const file = event.dataTransfer?.files?.[0] || null
  if (file) selectFile(file)
}

function clearFile() {
  selectFile(null)
  if (fileInputRef.value) fileInputRef.value.value = ''
}

async function refreshMine() {
  refreshingMine.value = true
  try {
    myItems.value = (await communityApi.mySubmissions()).items
  } catch (e) {
    showError('刷新投稿列表失败', (e as Error).message)
  } finally {
    refreshingMine.value = false
  }
}

async function syncMine() {
  syncingMine.value = true
  try {
    const res = await communityApi.syncSubmissions()
    myItems.value = res.items
    showSuccess(
      '同步完成',
      res.pruned > 0 ? `已同步最新投稿状态，并清理 ${res.pruned} 条远端已删除记录。` : '已同步最新投稿状态。',
    )
  } catch (e) {
    showError('同步失败', (e as Error).message)
  } finally {
    syncingMine.value = false
  }
}

async function withdrawSubmission(item: MySubmissionItem) {
  if (item.status !== 'pending' || withdrawingId.value) return
  if (
    !(await showConfirm({
      title: '撤回投稿',
      message: `确认撤回待审核投稿「${item.target_metadata?.title || item.target_exam_id} · ${item.submission_type_label}」（${item.id}）吗？`,
      tone: 'warn',
      confirmText: '确认撤回',
      confirmVariant: 'danger',
    }))
  ) {
    return
  }
  withdrawingId.value = item.id
  try {
    await communityApi.withdrawSubmission(item.id)
    myItems.value = myItems.value.filter(i => i.id !== item.id)
    showSuccess('撤回成功', `已撤回投稿 ${item.id}。`)
  } catch (e) {
    showError('撤回投稿失败', (e as Error).message)
  } finally {
    withdrawingId.value = null
  }
}

async function loadMeta() {
  try {
    const [tax, mine] = await Promise.all([communityApi.submissionTaxonomy(), communityApi.mySubmissions()])
    taxonomy.value = tax
    myItems.value = mine.items
    if (route.params.examId) examId.value = String(route.params.examId)
    else if (!examId.value && exams.value[0]) examId.value = exams.value[0].id
    if (typeof route.query.type === 'string' && tax.submission_types[route.query.type]) {
      submissionType.value = route.query.type
    }
    if (route.query.local === '1') {
      scenario.value = 'supplement'
      useLocalSource.value = true
    }
  } catch (e) {
    showError('加载投稿页面数据失败', (e as Error).message)
  }
}

async function submit() {
  if (!canSubmit.value) return
  busy.value = true
  try {
    const fd = new FormData()
    fd.append('submission_type', submissionType.value)
    fd.append('scenario', scenario.value)
    if (scenario.value === 'new_exam') {
      fd.append('level', level.value)
      fd.append('year', String(year.value))
      fd.append('month', String(month.value))
      fd.append('set_number', String(setNumber.value))
    } else {
      fd.append('exam_id', examId.value)
    }
    fd.append('use_local_source', effectiveUseLocal.value ? 'true' : 'false')
    fd.append('note', note.value.trim())
    if (!effectiveUseLocal.value && fileObj.value) {
      fd.append('file', fileObj.value, fileObj.value.name)
    }
    const created = await communityApi.submitContribution(fd)
    clearFile()
    note.value = ''
    myItems.value = (await communityApi.mySubmissions()).items
    showSuccess(
      '投稿已提交',
      `投稿已进入隔离审核队列（${created.id}），审核通过并发布后将在「我的投稿」自动回流状态。`,
      {
        label: '查看我的投稿',
        onClick: () => {
          activeTab.value = 'mine'
        },
      },
    )
  } catch (e) {
    showError('提交投稿失败', (e as Error).message)
  } finally {
    busy.value = false
  }
}

watch(exams, (list) => { if (!examId.value && list[0]) examId.value = list[0].id })
watch(examLevelFilter, () => {
  if (examYearFilter.value !== 'all' && !availableExamYears.value.includes(examYearFilter.value)) {
    examYearFilter.value = 'all'
  }
})
watch(filteredExams, (list) => {
  if (!list.length) {
    examId.value = ''
    return
  }
  if (!list.some(e => e.id === examId.value)) {
    examId.value = list[0].id
  }
})
watch(scenario, (nextScenario) => {
  if (nextScenario === 'replace' && !(REPLACE_ALLOWED_TYPES as readonly string[]).includes(submissionType.value)) {
    submissionType.value = 'exam_pdf'
    clearFile()
  }
})
watch([scenario, submissionType, examId, level, year, month, setNumber], () => {
  if (!canUseLocalSource.value) useLocalSource.value = false
  if (fileObj.value && !effectiveUseLocal.value) {
    void runPrecheck(fileObj.value)
  } else {
    precheckResult.value = null
  }
})

onMounted(() => { void loadMeta() })
onActivated(() => { void refreshMine() })
</script>

<template>
  <section class="community-page">
    <div class="community-header">
      <div>
        <h1>投稿贡献中心</h1>
        <p>向社区补充缺失原卷 PDF、听力音频、答案解析或本机校对补丁，或贡献题库尚未收录的新试卷（严格隔离待审）。</p>
      </div>
      <div class="community-tabs" role="tablist" aria-label="投稿页面视图" style="border:none;padding:0">
        <button role="tab" :aria-selected="activeTab === 'submit'" class="community-tab" :class="{ active: activeTab === 'submit' }" @click="activeTab = 'submit'">提交资料</button>
        <button role="tab" :aria-selected="activeTab === 'mine'" class="community-tab" :class="{ active: activeTab === 'mine' }" @click="activeTab = 'mine'">我的投稿（{{ myItems.length }}）</button>
      </div>
    </div>

    <div v-if="activeTab === 'submit'" class="sub-layout">
      <!-- Left: Guided 4-step contribution form -->
      <div class="comm-card sub-form-card">
        <section class="sub-step" aria-labelledby="sub-step-1">
          <div class="sub-step-head">
            <span class="sub-step-num">1</span>
            <div>
              <h2 id="sub-step-1">选择投稿场景</h2>
              <p class="small muted">根据您手头的资料情况选择对应场景</p>
            </div>
          </div>
          <div class="sub-scenario-grid" role="radiogroup" aria-label="投稿场景">
            <button
              v-for="opt in scenarioOptions"
              :key="opt.value"
              type="button"
              role="radio"
              :aria-checked="scenario === opt.value"
              class="sub-scenario-card"
              :class="{ active: scenario === opt.value }"
              @click="scenario = opt.value"
            >
              <span class="sub-scenario-title">{{ opt.title }}</span>
              <span class="sub-scenario-desc">{{ opt.desc }}</span>
            </button>
          </div>
        </section>

        <section class="sub-step" aria-labelledby="sub-step-2">
          <div class="sub-step-head">
            <span class="sub-step-num">2</span>
            <div>
              <h2 id="sub-step-2">确定资料类型与目标试卷</h2>
              <p class="small muted">{{ scenario === 'new_exam' ? '填写新试卷的考试级别与年份场次' : '选择要补充或更新的试卷及资料类型' }}</p>
            </div>
          </div>

          <div class="comm-form-row">
            <label for="sub-type-select">资料类型</label>
            <select id="sub-type-select" v-model="submissionType" class="comm-select">
              <option v-for="(def, key) in availableSubmissionTypes" :key="key" :value="key">{{ def.label }}</option>
            </select>
            <p v-if="scenario === 'replace'" class="small muted" style="margin: 2px 0 0">
              「已有试卷替换纠错」仅支持原卷 PDF、答案解析 PDF 与听力音频；正文与答案数据修改请前往「本地修订」或「报错纠错」。
            </p>
          </div>

          <div v-if="scenario !== 'new_exam'" class="comm-form-row" style="margin-bottom:0">
            <div class="sub-exam-filter-head">
              <label for="sub-exam-select">目标试卷（匹配 {{ filteredExams.length }} / {{ exams.length }} 套）</label>
              <button v-if="hasExamFilter" type="button" class="text-button" @click="clearExamFilters">清空筛选</button>
            </div>
            <div class="sub-exam-filters">
              <select v-model="examLevelFilter" class="comm-select" aria-label="按级别筛选目标试卷">
                <option value="all">全部级别</option>
                <option value="cet4">四级 (CET-4)</option>
                <option value="cet6">六级 (CET-6)</option>
              </select>
              <select v-model="examYearFilter" class="comm-select" aria-label="按年份筛选目标试卷">
                <option value="all">全部年份</option>
                <option v-for="y in availableExamYears" :key="y" :value="y">{{ y }} 年</option>
              </select>
              <input
                v-model="examQuery"
                type="search"
                class="comm-input"
                aria-label="搜索目标试卷"
                placeholder="搜索年份、月份、套号或编号"
              />
            </div>
            <select id="sub-exam-select" v-model="examId" class="comm-select" :disabled="!filteredExams.length">
              <option v-if="!filteredExams.length" value="">没有匹配的试卷，请调整筛选条件</option>
              <option v-for="e in filteredExams" :key="e.id" :value="e.id">{{ e.title }}（{{ e.id }}）</option>
            </select>
          </div>

          <div v-if="scenario === 'new_exam'" class="comm-grid-4">
            <div class="comm-form-row">
              <label for="sub-level">级别</label>
              <select id="sub-level" v-model="level" class="comm-select">
                <option value="cet4">四级 (CET-4)</option>
                <option value="cet6">六级 (CET-6)</option>
              </select>
            </div>
            <div class="comm-form-row">
              <label for="sub-year">年份</label>
              <input id="sub-year" v-model.number="year" type="number" min="2000" max="2099" class="comm-input" />
            </div>
            <div class="comm-form-row">
              <label for="sub-month">月份</label>
              <input id="sub-month" v-model.number="month" type="number" min="1" max="12" class="comm-input" />
            </div>
            <div class="comm-form-row">
              <label for="sub-set">套号</label>
              <select id="sub-set" v-model.number="setNumber" class="comm-select">
                <option :value="1">第 1 套</option>
                <option :value="2">第 2 套</option>
                <option :value="3">第 3 套</option>
              </select>
            </div>
          </div>
          <div v-if="newExamAlreadyExists" class="comm-banner warn" style="margin-top:8px">
            <strong>题库已收录 {{ newExamId }}：</strong>请切换上方场景为「已有试卷补缺」或「已有试卷替换纠错」。
          </div>
          <div v-if="supplementMissingError" class="comm-banner warn" style="margin-top:8px">
            <strong>无法使用「已有试卷补缺」：</strong>{{ supplementMissingError }}
          </div>
        </section>

        <section class="sub-step" aria-labelledby="sub-step-3">
          <div class="sub-step-head">
            <span class="sub-step-num">3</span>
            <div>
              <h2 id="sub-step-3">提供资料文件</h2>
              <p class="small muted">支持格式：{{ allowedExtensions.join(' / ') || '按类型校验' }}</p>
            </div>
          </div>

          <div v-if="canUseLocalSource" class="sub-source-switch" role="group" aria-label="资料来源方式">
            <button
              type="button"
              class="sub-source-option"
              :class="{ active: !useLocalSource }"
              @click="useLocalSource = false"
            >
              上传本地文件
            </button>
            <button
              type="button"
              class="sub-source-option"
              :class="{ active: useLocalSource }"
              @click="useLocalSource = true"
            >
              直接打包本机{{ submissionType === 'exam_patch' ? '修订补丁' : '已生成答案' }}
            </button>
          </div>

          <div v-if="effectiveUseLocal" class="comm-banner" :class="missingLocalPatch ? 'warn' : ''">
            <template v-if="missingLocalPatch">
              当前选中的试卷尚未检测到本地修订记录，请先前往「本地修订」保存修改，或切换为“上传本地文件”。
            </template>
            <template v-else>
              将自动打包本机 {{ submissionType === 'exam_patch' ? 'local/overrides 修订补丁' : 'local/answers 答案数据' }} 并提交审核，无需手动导出上传。
            </template>
          </div>

          <div v-else>
            <input
              ref="fileInputRef"
              type="file"
              class="sr-only"
              :accept="allowedExtensions.join(',')"
              @change="onFileChange"
            />
            <div
              class="sub-dropzone"
              :class="{ 'is-dragover': dragOver, 'has-file': Boolean(fileObj) }"
              tabindex="0"
              role="button"
              :aria-label="fileObj ? `已选择文件 ${fileObj.name}，点击更换` : '点击或拖拽文件到此处上传'"
              @click="fileInputRef?.click()"
              @keydown.enter.prevent="fileInputRef?.click()"
              @keydown.space.prevent="fileInputRef?.click()"
              @dragover.prevent="dragOver = true"
              @dragleave.prevent="dragOver = false"
              @drop.prevent="onDropFile"
            >
              <template v-if="!fileObj">
                <div class="sub-dropzone-icon"><Icon name="upload" /></div>
                <div class="sub-dropzone-title">点击选择文件，或将文件拖拽至此处</div>
                <div class="small muted">允许格式：{{ allowedExtensions.join('、') || '由服务端校验' }}</div>
              </template>
              <template v-else>
                <div class="sub-file-row" @click.stop>
                  <div class="sub-file-info">
                    <Icon name="file" />
                    <div>
                      <div class="sub-file-name">{{ fileObj.name }}</div>
                      <div class="small muted">{{ formatBytes(fileObj.size) }}</div>
                    </div>
                  </div>
                  <div class="sub-file-actions">
                    <button type="button" class="secondary-button" @click="fileInputRef?.click()">更换文件</button>
                    <button type="button" class="text-button" @click="clearFile">移除</button>
                  </div>
                </div>
              </template>
            </div>

            <div v-if="prechecking" class="comm-banner sub-precheck-banner">
              <span class="spinner"></span>
              <span>正在进行格式、大小与 SHA256 去重校验…</span>
            </div>
            <div v-else-if="precheckResult" class="comm-banner sub-precheck-banner" :class="precheckResult.ok ? '' : 'error'">
              <Icon :name="precheckResult.ok ? 'check' : 'alert'" />
              <span v-if="precheckResult.ok">前置校验通过（格式、大小与 SHA256 去重无异常）。</span>
              <span v-else>{{ precheckResult.errors.join('；') }}</span>
            </div>
          </div>
        </section>

        <section class="sub-step" aria-labelledby="sub-step-4">
          <div class="sub-step-head">
            <span class="sub-step-num">4</span>
            <div>
              <h2 id="sub-step-4">补充说明与提交</h2>
              <p class="small muted">简要说明文件来源、清晰度或修订内容（选填）</p>
            </div>
          </div>

          <div class="comm-form-row" style="margin-bottom:0">
            <label for="sub-note" class="sr-only">补充说明</label>
            <textarea
              id="sub-note"
              v-model="note"
              class="comm-textarea"
              rows="3"
              placeholder="如：高清无水印扫描版 / 修正仔细阅读第 47 题漏字"
            ></textarea>
          </div>
        </section>

        <footer class="sub-submit-bar">
          <span class="small muted">{{ submitHint }}</span>
          <button class="primary-button" :disabled="!canSubmit" @click="submit">
            <Icon name="upload" />{{ busy ? '正在提交…' : '提交至待审核队列' }}
          </button>
        </footer>
      </div>

      <!-- Right: Live context & checklist -->
      <aside class="sub-aside" aria-label="目标试卷状态与投稿说明">
        <div class="comm-card">
          <h2 class="sub-aside-title">
            {{ scenario === 'new_exam' ? '新试卷目标预览' : '目标试卷当前资料状态' }}
          </h2>

          <template v-if="scenario !== 'new_exam' && selectedExam">
            <div class="sub-exam-meta">
              <strong>{{ selectedExam.title }}</strong>
              <span class="small muted">{{ selectedExam.id }} · 官方 {{ selectedExam.official_version || `v${selectedExam.official_revision || 0}` }}</span>
            </div>
            <div class="sub-status-grid">
              <div class="sub-status-item">
                <span class="small muted">原卷 PDF</span>
                <span class="comm-badge" :class="selectedExam.has_exam_pdf ? 'green' : 'amber'">
                  {{ selectedExam.has_exam_pdf ? '已挂载' : '缺失' }}
                </span>
              </div>
              <div class="sub-status-item">
                <span class="small muted">答案 PDF</span>
                <span class="comm-badge" :class="selectedExam.has_answer_pdf ? 'green' : 'amber'">
                  {{ selectedExam.has_answer_pdf ? '已挂载' : '缺失' }}
                </span>
              </div>
              <div class="sub-status-item">
                <span class="small muted">听力音频</span>
                <span class="comm-badge" :class="selectedExam.audio ? 'green' : 'amber'">
                  {{ selectedExam.audio ? '已挂载' : '缺失' }}
                </span>
              </div>
              <div class="sub-status-item">
                <span class="small muted">本地修订</span>
                <span class="comm-badge" :class="selectedExam.local_modified ? 'green' : 'neutral'">
                  {{ selectedExam.local_modified ? `已有 (${selectedExam.modified_parts?.length || 0})` : '无' }}
                </span>
              </div>
            </div>
          </template>

          <template v-else-if="scenario === 'new_exam'">
            <div class="sub-exam-meta">
              <strong>{{ year }} 年 {{ month }} 月 {{ level === 'cet4' ? '四级 (CET-4)' : '六级 (CET-6)' }} 第 {{ setNumber }} 套</strong>
              <span class="small muted">将作为新收录试卷进入隔离审核队列，审核通过后并入题库。</span>
            </div>
          </template>

          <p v-else class="small muted" style="margin-top:8px">请选择目标试卷以查看当前资源挂载状态。</p>
        </div>

        <div class="comm-card">
          <h2 class="sub-aside-title">投稿清单与审核流程</h2>
          <dl class="sub-checklist">
            <div>
              <dt>投稿场景</dt>
              <dd>{{ scenarioOptions.find(o => o.value === scenario)?.title }}</dd>
            </div>
            <div>
              <dt>资料类型</dt>
              <dd>{{ currentTypeDef?.label || submissionType }}</dd>
            </div>
            <div>
              <dt>资料来源</dt>
              <dd>{{ effectiveUseLocal ? '本机数据自动打包' : fileObj ? fileObj.name : '未选择文件' }}</dd>
            </div>
            <div>
              <dt>前置校验</dt>
              <dd>
                <span v-if="effectiveUseLocal" class="comm-badge green">本机打包</span>
                <span v-else-if="prechecking" class="comm-badge amber">校验中</span>
                <span v-else-if="precheckResult?.ok" class="comm-badge green">已通过</span>
                <span v-else-if="precheckResult && !precheckResult.ok" class="comm-badge red">未通过</span>
                <span v-else class="comm-badge neutral">待上传</span>
              </dd>
            </div>
          </dl>
          <ol class="sub-flow-notes small muted">
            <li>上传后自动进行格式、大小与 SHA256 去重校验。</li>
            <li>所有投稿均进入隔离待审队列，不会直接改写正式题库。</li>
            <li>管理员审核通过并发布后，「我的投稿」会自动同步最新状态。</li>
          </ol>
        </div>
      </aside>
    </div>

    <div v-else class="comm-card">
      <div class="sub-mine-header">
        <div>
          <h2>我的投稿记录（{{ myItems.length }}）</h2>
          <div class="sub-mine-filters">
            <button type="button" class="community-tab" :class="{ active: mineFilter === 'all' }" @click="mineFilter = 'all'">全部（{{ mineCounts.all }}）</button>
            <button type="button" class="community-tab" :class="{ active: mineFilter === 'pending' }" @click="mineFilter = 'pending'">待审核（{{ mineCounts.pending }}）</button>
            <button type="button" class="community-tab" :class="{ active: mineFilter === 'accepted' }" @click="mineFilter = 'accepted'">已采纳（{{ mineCounts.accepted }}）</button>
            <button type="button" class="community-tab" :class="{ active: mineFilter === 'rejected' }" @click="mineFilter = 'rejected'">未通过（{{ mineCounts.rejected }}）</button>
          </div>
        </div>
        <button type="button" class="secondary-button" :disabled="refreshingMine || syncingMine" @click="syncMine">
          <Icon name="sync" />
          <span>{{ syncingMine ? '同步中...' : '同步最新投稿状态' }}</span>
        </button>
      </div>

      <p v-if="!filteredMyItems.length" class="muted small" style="margin-top:12px">
        {{ myItems.length ? '当前筛选条件下暂无投稿记录。' : '您尚未提交过投稿资料。' }}
      </p>
      <div v-else class="comm-list" style="margin-top:12px">
        <div v-for="item in filteredMyItems" :key="item.id" class="comm-diff-item">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
            <div>
              <strong>{{ item.target_metadata?.title || item.target_exam_id }}</strong>
              <span class="comm-badge neutral" style="margin-left:6px">{{ item.submission_type_label }}</span>
              <span class="small muted"> · {{ item.scenario_label }}<template v-if="item.file?.original_filename"> · {{ item.file.original_filename }} ({{ formatBytes(item.file.size) }})</template></span>
            </div>
            <div style="display:flex;align-items:center;gap:8px">
              <span class="comm-badge" :class="item.status === 'accepted' ? 'green' : item.status === 'rejected' ? 'red' : 'amber'">{{ item.status_label }}</span>
              <button
                v-if="item.status === 'pending'"
                class="secondary-button"
                style="padding:3px 10px;font-size:12px"
                :disabled="withdrawingId === item.id"
                @click="withdrawSubmission(item)"
              >
                {{ withdrawingId === item.id ? '撤回中…' : '撤回' }}
              </button>
            </div>
          </div>
          <div class="small muted" style="margin-top:6px">投稿编号：{{ item.id }} · 提交时间：{{ formatTime(item.created_at) }}</div>
          <div v-if="item.reject_reason_label || item.review_note" class="sub-review-note small">
            审校反馈：{{ item.reject_reason_label || '' }} {{ item.review_note || '' }}
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.sub-notice-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.sub-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(290px, 0.85fr);
  gap: 16px;
  align-items: start;
}
.sub-form-card {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.sub-step {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--line);
}
.sub-step:last-of-type {
  padding-bottom: 0;
  border-bottom: 0;
}
.sub-step-head {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}
.sub-step-num {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: #e8f1e4;
  color: var(--green);
  font: 700 13px Georgia, serif;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 1px;
}
.sub-step-head h2 {
  font-size: 15px;
  font-weight: 600;
  margin: 0;
}
.sub-scenario-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.sub-scenario-card {
  text-align: left;
  padding: 11px 12px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: #fafaf6;
  display: flex;
  flex-direction: column;
  gap: 4px;
  transition: border-color 0.15s, background-color 0.15s;
}
.sub-scenario-card:hover {
  border-color: #b6c5b3;
  background: #f5f7f0;
}
.sub-scenario-card.active {
  border-color: var(--green);
  background: #edf5ea;
}
.sub-scenario-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
}
.sub-scenario-card.active .sub-scenario-title {
  color: var(--green);
}
.sub-scenario-desc {
  font-size: 11px;
  line-height: 1.5;
  color: var(--muted);
}
.sub-source-switch {
  display: inline-grid;
  grid-template-columns: repeat(2, auto);
  gap: 4px;
  padding: 4px;
  background: #eff2ea;
  border-radius: 8px;
  align-self: flex-start;
}
.sub-source-option {
  border: 0;
  background: transparent;
  padding: 6px 12px;
  border-radius: 6px;
  font-size: 12px;
  color: var(--muted);
}
.sub-source-option.active {
  background: var(--paper);
  color: var(--green);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(24, 60, 52, 0.08);
}
.sub-dropzone {
  border: 1.5px dashed #b9c5b4;
  border-radius: 10px;
  padding: 20px 16px;
  background: #fafaf6;
  text-align: center;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  transition: border-color 0.15s, background-color 0.15s;
}
.sub-dropzone:hover,
.sub-dropzone.is-dragover {
  border-color: var(--green);
  background: #f1f6ee;
}
.sub-dropzone.has-file {
  border-style: solid;
  border-color: #b9d3c3;
  background: #f6faf6;
  text-align: left;
  align-items: stretch;
  padding: 12px 14px;
}
.sub-dropzone-icon {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: #e8f1e4;
  color: var(--green);
  display: grid;
  place-items: center;
}
.sub-dropzone-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
}
.sub-file-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.sub-file-info {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.sub-file-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  word-break: break-all;
}
.sub-file-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.sub-precheck-banner {
  margin-top: 10px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.sub-submit-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 14px;
  border-top: 1px solid var(--line);
  flex-wrap: wrap;
}
.sub-aside {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.sub-aside-title {
  font-size: 15px;
  font-weight: 600;
  margin-bottom: 10px;
}
.sub-exam-meta {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 12px;
}
.sub-status-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
.sub-status-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: #fafaf6;
}
.sub-checklist {
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sub-checklist > div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 12px;
  padding-bottom: 6px;
  border-bottom: 1px dashed #e6eadf;
}
.sub-checklist dt {
  color: var(--muted);
}
.sub-checklist dd {
  margin: 0;
  font-weight: 600;
  color: var(--ink);
  text-align: right;
  word-break: break-all;
}
.sub-flow-notes {
  margin: 12px 0 0;
  padding-left: 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.sub-mine-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.sub-mine-filters {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 10px;
}
.sub-review-note {
  margin-top: 6px;
  padding: 6px 10px;
  border-radius: 6px;
  background: #f3f5ee;
  color: var(--ink);
}
.sub-exam-filter-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.sub-exam-filters {
  display: grid;
  grid-template-columns: 120px 110px minmax(0, 1fr);
  gap: 8px;
  margin-bottom: 4px;
}
@media (max-width: 960px) {
  .sub-layout {
    grid-template-columns: 1fr;
  }
  .sub-scenario-grid {
    grid-template-columns: 1fr;
  }
  .sub-exam-filters {
    grid-template-columns: 1fr;
  }
}
</style>

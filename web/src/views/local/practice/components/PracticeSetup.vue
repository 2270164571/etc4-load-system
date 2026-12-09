<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Part } from '../../../../api/types'
import type { PracticeAttempt, PracticeMode, PracticeWorkspace } from '../../../../api/practice-types'
import Icon from '../../../../components/Icon.vue'
import { ALL_PARTS, PART_LABELS, formatDateTime, formatDuration } from '../composables/usePracticePage'
import { PART_CET_MAX, summarizeAttemptScores } from '../composables/practiceScores'

const props = defineProps<{
  workspace: PracticeWorkspace
  busy: boolean
}>()

const emit = defineEmits<{
  start: [mode: PracticeMode, parts: Part[], timeLimitSeconds: number | null]
  open: [attempt: PracticeAttempt]
  remove: [attemptId: string]
}>()

const mode = ref<PracticeMode>('mock')
const freeParts = ref<Part[]>([])
const freeTimerMinutes = ref<number>(0)

const TIMER_PRESETS = [
  { label: '正计时', minutes: 0 },
  { label: '15 分钟', minutes: 15 },
  { label: '30 分钟', minutes: 30 },
  { label: '45 分钟', minutes: 45 },
  { label: '60 分钟', minutes: 60 },
]

const OBJECTIVE_PARTS: Part[] = ['listening', 'reading_a', 'reading_b', 'reading_c']
const SUBJECTIVE_PARTS: Part[] = ['writing', 'translation']

const PART_ICONS: Record<Part, 'edit' | 'headphones' | 'layers' | 'search' | 'book' | 'file'> = {
  writing: 'edit',
  listening: 'headphones',
  reading_a: 'layers',
  reading_b: 'search',
  reading_c: 'book',
  translation: 'file',
}

const availableParts = computed<Part[]>(() =>
  ALL_PARTS.filter(part => props.workspace.sections[part]?.available)
)

watch(
  availableParts,
  list => {
    if (!freeParts.value.length && list.length) {
      freeParts.value = [...list]
    }
  },
  { immediate: true },
)

const selectedParts = computed<Part[]>(() =>
  mode.value === 'mock' ? (availableParts.value.length ? availableParts.value : [...ALL_PARTS]) : freeParts.value
)

interface SectionBlueprintItem {
  part: Part
  label: string
  icon: 'edit' | 'headphones' | 'layers' | 'search' | 'book' | 'file'
  available: boolean
  maxScore: number
  meta: string
  description: string
}

function normalizeText(text?: string | null): string {
  return (text || '').replace(/\s+/g, ' ').trim()
}

function stripDirectionsPrefix(text?: string | null): string {
  return normalizeText(text).replace(/^Directions:\s*/i, '').trim()
}

const sectionBlueprints = computed<SectionBlueprintItem[]>(() => {
  const s = props.workspace.sections
  return ALL_PARTS.map(part => {
    if (part === 'writing') {
      const w = s.writing
      const minW = w.word_limit?.min
      const maxW = w.word_limit?.max
      const wordTag = minW && maxW ? `${minW}–${maxW} 词` : minW ? `不少于 ${minW} 词` : '按题目要求作答'
      const figTag = w.figures?.length ? ` · 含 ${w.figures.length} 张图` : ''
      return {
        part,
        label: PART_LABELS[part],
        icon: PART_ICONS[part],
        available: w.available,
        maxScore: props.workspace.rubrics?.writing?.cet_weight_score ?? PART_CET_MAX.writing,
        meta: `主观写作 · ${wordTag}${figTag}`,
        description:
          stripDirectionsPrefix(w.directions) ||
          'For this part, you are allowed 30 minutes to write a short essay.',
      }
    }

    if (part === 'listening') {
      const l = s.listening
      const notice = normalizeText(l.availability_notice?.text || l.omitted_note)
      return {
        part,
        label: PART_LABELS[part],
        icon: PART_ICONS[part],
        available: l.available,
        maxScore: PART_CET_MAX.listening,
        meta: l.available ? `${l.questions.length} 题 · ${l.audio ? '含配套音频' : '音频待补充'}` : '暂无听力资源',
        description: !l.available && notice
          ? notice
          : stripDirectionsPrefix(l.groups[0]?.directions) ||
            'In this section, you will hear three news reports, two long conversations and three passages.',
      }
    }

    if (part === 'reading_a') {
      const ra = s.reading_a
      return {
        part,
        label: PART_LABELS[part],
        icon: PART_ICONS[part],
        available: ra.available,
        maxScore: PART_CET_MAX.reading_a,
        meta: `${ra.questions.length} 空 · ${ra.word_bank.length} 词库选填`,
        description:
          stripDirectionsPrefix(ra.directions) ||
          'In this section, there is a passage with ten blanks. You are required to select one word for each blank from a list of choices given in a word bank.',
      }
    }

    if (part === 'reading_b') {
      const rb = s.reading_b
      return {
        part,
        label: PART_LABELS[part],
        icon: PART_ICONS[part],
        available: rb.available,
        maxScore: PART_CET_MAX.reading_b,
        meta: `${rb.questions.length} 题 · ${rb.paragraphs.length} 段信息匹配`,
        description:
          stripDirectionsPrefix(rb.directions) ||
          'In this section, you are going to read a passage with ten statements attached to it. Each statement contains information given in one of the paragraphs.',
      }
    }

    if (part === 'reading_c') {
      const rc = s.reading_c
      const totalQ = rc.passages.reduce((acc, p) => acc + (p.questions?.length || 0), 0)
      return {
        part,
        label: PART_LABELS[part],
        icon: PART_ICONS[part],
        available: rc.available,
        maxScore: PART_CET_MAX.reading_c,
        meta: `${rc.passages.length} 篇文章 · ${totalQ} 道单选题`,
        description:
          stripDirectionsPrefix(rc.directions) ||
          'There are 2 passages in this section. Each passage is followed by some questions or unfinished statements.',
      }
    }

    const tr = s.translation
    return {
      part,
      label: PART_LABELS[part],
      icon: PART_ICONS[part],
      available: tr.available,
      maxScore: props.workspace.rubrics?.translation?.cet_weight_score ?? PART_CET_MAX.translation,
      meta: `主观翻译 · ${tr.paragraphs.length || 1} 段汉译英`,
      description:
        stripDirectionsPrefix(tr.directions) ||
        'For this part, you are allowed 30 minutes to translate a passage from Chinese into English.',
    }
  })
})

const bestAccuracyText = computed(() => {
  const acc = props.workspace.summary?.best_objective_accuracy
  if (acc === null || acc === undefined) return '—'
  return `${Math.round(acc * 100)}%`
})

const attemptScoreMap = computed(() => {
  const map = new Map<string, ReturnType<typeof summarizeAttemptScores>>()
  for (const att of props.workspace.attempts) {
    if (att.status === 'submitted') {
      map.set(att.id, summarizeAttemptScores(att, props.workspace.rubrics))
    }
  }
  return map
})

function toggleFreePart(part: Part) {
  if (!props.workspace.sections[part]?.available) return
  if (freeParts.value.includes(part)) {
    freeParts.value = freeParts.value.filter(p => p !== part)
  } else {
    freeParts.value = ALL_PARTS.filter(p => p === part || freeParts.value.includes(p))
  }
}

function selectPresetParts(preset: 'all' | 'objective' | 'subjective' | 'clear') {
  if (preset === 'clear') {
    freeParts.value = []
    return
  }
  const pool =
    preset === 'all'
      ? availableParts.value
      : preset === 'objective'
        ? availableParts.value.filter(p => OBJECTIVE_PARTS.includes(p))
        : availableParts.value.filter(p => SUBJECTIVE_PARTS.includes(p))
  freeParts.value = [...pool]
}

function handleStart() {
  if (!selectedParts.value.length) return
  const limit =
    mode.value === 'mock'
      ? 125 * 60
      : freeTimerMinutes.value > 0
        ? freeTimerMinutes.value * 60
        : null
  emit('start', mode.value, selectedParts.value, limit)
}
</script>

<template>
  <div class="practice-setup-grid">
    <section class="practice-card practice-setup-main" aria-labelledby="practice-start-title">
      <div class="practice-setup-head">
        <div>
          <h2 id="practice-start-title">开始新的答题</h2>
          <p class="practice-card-sub">
            每次作答都会记录开始时间、交卷时间、总耗时、各板块耗时与作答轨迹，并保存在本机。
          </p>
        </div>
        <div class="practice-availability-pill">
          可用板块 <strong>{{ availableParts.length }}</strong> / {{ ALL_PARTS.length }}
        </div>
      </div>

      <div class="practice-mode-segmented" role="radiogroup" aria-label="选择答题模式">
        <button
          type="button"
          class="practice-mode-seg-btn"
          :class="{ active: mode === 'mock' }"
          role="radio"
          :aria-checked="mode === 'mock'"
          @click="mode = 'mock'"
        >
          <span class="practice-mode-seg-title">全真模考</span>
          <span class="practice-mode-seg-sub">全卷可用板块 · 125 分钟标准倒计时</span>
        </button>
        <button
          type="button"
          class="practice-mode-seg-btn"
          :class="{ active: mode === 'free' }"
          role="radio"
          :aria-checked="mode === 'free'"
          @click="mode = 'free'"
        >
          <span class="practice-mode-seg-title">自由练习</span>
          <span class="practice-mode-seg-sub">自选单个或多个板块 · 支持自定义限时</span>
        </button>
      </div>

      <div class="practice-blueprint-section">
        <div class="practice-blueprint-header">
          <div class="practice-blueprint-title">
            <strong>{{ mode === 'free' ? '勾选练习板块与题目说明' : '本卷板块与题目答题说明' }}</strong>
            <span class="practice-blueprint-count">
              {{ mode === 'free' ? `已选 ${freeParts.length} / ${availableParts.length}` : `共 ${selectedParts.length} 个可用板块` }}
            </span>
          </div>
          <div v-if="mode === 'free'" class="practice-quick-select">
            <button type="button" class="practice-chip-btn" @click="selectPresetParts('all')">全选可用</button>
            <button type="button" class="practice-chip-btn" @click="selectPresetParts('objective')">仅客观题</button>
            <button type="button" class="practice-chip-btn" @click="selectPresetParts('subjective')">仅主观题</button>
            <button type="button" class="practice-chip-btn" @click="selectPresetParts('clear')">清空</button>
          </div>
          <span v-else class="practice-blueprint-mode-note">全真模考自动包含全部可用板块</span>
        </div>

        <div class="practice-blueprint-list">
          <label
            v-for="item in sectionBlueprints"
            :key="item.part"
            class="practice-blueprint-card"
            :class="{
              selected: mode === 'free' && freeParts.includes(item.part),
              disabled: !item.available,
              selectable: mode === 'free' && item.available,
            }"
          >
            <div class="practice-blueprint-lead">
              <input
                v-if="mode === 'free'"
                type="checkbox"
                :checked="freeParts.includes(item.part)"
                :disabled="!item.available"
                :aria-label="`选择${item.label}`"
                @change="toggleFreePart(item.part)"
              />
              <span v-else class="practice-blueprint-part-icon" :class="{ included: item.available }">
                <Icon :name="item.icon" />
              </span>
            </div>

            <div class="practice-blueprint-body">
              <div class="practice-blueprint-top">
                <div class="practice-blueprint-name-group">
                  <strong class="practice-blueprint-name">{{ item.label }}</strong>
                  <span class="practice-blueprint-meta">{{ item.meta }}</span>
                </div>
                <div class="practice-blueprint-right">
                  <span v-if="!item.available" class="practice-status-tag unavailable">暂无资源</span>
                  <span class="practice-blueprint-max-score">总分 {{ item.maxScore }} 分</span>
                </div>
              </div>
              <p class="practice-blueprint-desc">{{ item.description }}</p>
            </div>
          </label>
        </div>
      </div>

      <div class="practice-setup-footer">
        <div v-if="mode === 'free'" class="practice-timer-config">
          <span class="practice-timer-label">限时设置：</span>
          <div class="practice-timer-presets">
            <button
              v-for="preset in TIMER_PRESETS"
              :key="preset.minutes"
              type="button"
              class="practice-chip-btn"
              :class="{ active: freeTimerMinutes === preset.minutes }"
              @click="freeTimerMinutes = preset.minutes"
            >
              {{ preset.label }}
            </button>
          </div>
          <label class="practice-timer-custom">
            <input
              v-model.number="freeTimerMinutes"
              type="number"
              min="0"
              max="240"
              aria-label="自定义限时分钟数"
            />
            <span>分钟</span>
          </label>
        </div>
        <div v-else class="practice-mock-hint">
          <Icon name="info" />
          <span>全真模考将开启 <strong>125 分钟</strong> 标准倒计时，支持中途暂停与提前核对单个板块。</span>
        </div>

        <button
          type="button"
          class="primary-button practice-start-btn"
          :disabled="busy || !selectedParts.length"
          @click="handleStart"
        >
          {{ busy ? '正在创建记录…' : mode === 'mock' ? '开始全真模考' : `开始自由练习（${selectedParts.length}）` }}
        </button>
      </div>
    </section>

    <section class="practice-card practice-setup-history" aria-labelledby="practice-history-title">
      <div class="practice-setup-head">
        <div>
          <h2 id="practice-history-title">本卷答题记录（{{ workspace.attempts.length }}）</h2>
          <p class="practice-card-sub">支持继续未完成草稿，或回看历史交卷的用时明细、自评与 AI 批改。</p>
        </div>
      </div>

      <div class="practice-summary-strip">
        <div class="practice-summary-pill">
          <span>累计作答</span>
          <strong>{{ workspace.summary?.total_attempts ?? workspace.attempts.length }} 次</strong>
        </div>
        <div class="practice-summary-pill">
          <span>已交卷</span>
          <strong>{{ workspace.summary?.submitted_count ?? 0 }} 次</strong>
        </div>
        <div class="practice-summary-pill">
          <span>最佳客观题</span>
          <strong>{{ bestAccuracyText }}</strong>
        </div>
      </div>

      <div v-if="workspace.attempts.some(a => a.status === 'submitted')" class="practice-score-legend">
        <span><i class="dot graded" />已出分</span>
        <span><i class="dot no_answer" />无答案</span>
        <span><i class="dot ungraded" />未批改</span>
      </div>

      <div v-if="!workspace.attempts.length" class="practice-history-empty">
        <div class="practice-empty-icon">
          <Icon name="book" />
        </div>
        <strong>暂无本套试卷的作答记录</strong>
        <p>在左侧选择「全真模考」或勾选「自由练习」板块后，点击右下角按钮即可开始答题。</p>
      </div>

      <div v-else class="practice-history-list">
        <article v-for="att in workspace.attempts" :key="att.id" class="practice-history-item">
          <div class="practice-history-top">
            <div class="practice-history-badges">
              <span class="practice-badge mode">{{ att.mode === 'mock' ? '全真模考' : '自由练习' }}</span>
              <span class="practice-badge" :class="att.status === 'submitted' ? 'submitted' : 'in-progress'">
                {{ att.status === 'submitted' ? '已交卷' : '进行中' }}
              </span>
            </div>
            <span class="practice-history-duration">总耗时 {{ formatDuration(att.elapsed_seconds) }}</span>
          </div>

          <template v-if="att.status === 'submitted' && attemptScoreMap.get(att.id)">
            <div class="practice-score-row-head">
              <span class="practice-score-total-label">总分</span>
              <strong v-if="attemptScoreMap.get(att.id)!.totalScore !== null" class="practice-score-total-val">
                {{ attemptScoreMap.get(att.id)!.totalScore }}<span>/{{ attemptScoreMap.get(att.id)!.maxPossibleScore }}</span>
              </strong>
              <span v-else class="practice-score-total-none">无</span>
            </div>

            <div class="practice-score-strip">
              <div
                v-for="ps in attemptScoreMap.get(att.id)!.parts"
                :key="ps.part"
                class="practice-score-cell"
                :class="ps.status"
                :title="`${ps.label}：${ps.detailText}`"
              >
                <span class="practice-score-cell-name">{{ ps.label }}</span>
                <strong class="practice-score-cell-val">{{ ps.badgeText }}</strong>
              </div>
            </div>
          </template>
          <div v-else class="practice-history-parts">
            <span v-for="part in att.selected_parts" :key="part" class="practice-history-part-tag">
              {{ PART_LABELS[part] }}
            </span>
          </div>

          <div class="practice-history-footer">
            <div class="practice-history-meta">
              <span>开始：{{ formatDateTime(att.started_at) }}</span>
              <span v-if="att.submitted_at">交卷：{{ formatDateTime(att.submitted_at) }}</span>
              <span v-else>最近保存：{{ formatDateTime(att.updated_at) }}</span>
            </div>

            <div class="practice-history-actions">
              <button type="button" class="text-button" :disabled="busy" @click="$emit('remove', att.id)">删除</button>
              <button type="button" class="secondary-button" @click="$emit('open', att)">
                {{ att.status === 'submitted' ? '查看报告与批改' : '继续答题' }}
              </button>
            </div>
          </div>
        </article>
      </div>
    </section>
  </div>
</template>

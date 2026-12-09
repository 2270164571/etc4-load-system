<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import type {
  PracticeAttempt,
  PracticeRubric,
  PracticeWorkspace,
  SubjectivePart,
} from '../../../../api/practice-types'
import { PART_LABELS, formatDateTime } from '../composables/usePracticePage'

const props = defineProps<{
  part: SubjectivePart
  attempt: PracticeAttempt
  rubric: PracticeRubric
  workspace: PracticeWorkspace
  busy: boolean
  aiBusy: boolean
}>()

const emit = defineEmits<{
  saveSelf: [part: SubjectivePart, score: number | null, checks: Record<string, boolean>, notes: string]
  runAi: [part: SubjectivePart]
}>()

const selfScore = ref<number | null>(null)
const selfNotes = ref('')
const checks = reactive<Record<string, boolean>>({})
const showRubric = ref(true)
const showRef = ref(false)

watch(
  () => [props.part, props.attempt.id, props.attempt.subjective_evaluations?.[props.part]?.self_eval],
  () => {
    const existing = props.attempt.subjective_evaluations?.[props.part]?.self_eval
    selfScore.value = existing?.score ?? null
    selfNotes.value = existing?.notes ?? ''
    for (const dim of props.rubric.dimensions) {
      checks[dim.key] = Boolean(existing?.criteria_checks?.[dim.key])
    }
  },
  { immediate: true },
)

const userAnswer = () => props.attempt.subjective_answers?.[props.part] || { text: '', word_count: 0 }
const aiEval = () => props.attempt.subjective_evaluations?.[props.part]?.ai_eval || null
</script>

<template>
  <section class="practice-card" style="gap:14px">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
      <div>
        <h3 style="margin:0;font-size:16px">{{ PART_LABELS[part] }} · 评分与复盘（15 分制）</h3>
        <p class="practice-card-sub">
          你的作答共 {{ userAnswer().word_count }} 词 · 支持依据评分标准自评，或调用大模型一键 AI 批改
        </p>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button type="button" class="text-button" @click="showRubric = !showRubric">
          {{ showRubric ? '收起评分标准' : '查看评分标准' }}
        </button>
        <button type="button" class="text-button" @click="showRef = !showRef">
          {{ showRef ? '收起参考答案' : '对照参考答案' }}
        </button>
      </div>
    </div>

    <div v-if="showRubric" class="practice-rubric-list">
      <strong>大学英语四六级{{ PART_LABELS[part] }}评分标准（15 分制 · 折合 106.5 分）</strong>
      <div v-for="band in rubric.bands" :key="band.band">
        <strong>{{ band.band }}：</strong><span>{{ band.summary }}</span>
      </div>
    </div>

    <div style="background:#fafbf8;border:1px solid var(--line);border-radius:8px;padding:10px 12px;font-size:13px;line-height:1.7">
      <strong>你的作答：</strong>
      <div v-if="userAnswer().text" style="margin-top:6px;display:flex;flex-direction:column;gap:10px">
        <p
          v-for="(para, idx) in userAnswer().text.split(/\r?\n+/).filter(Boolean)"
          :key="idx"
          style="margin:0;white-space:pre-wrap"
        >
          {{ para }}
        </p>
      </div>
      <div v-else style="margin-top:6px;color:var(--muted)">（本次未填写内容）</div>
    </div>

    <div v-if="showRef" style="background:#f4f7f1;border:1px solid #c7d8be;border-radius:8px;padding:10px 12px;font-size:13px;line-height:1.7">
      <strong>参考{{ part === 'writing' ? '范文' : '译文' }}：</strong>
      <template v-if="part === 'writing' && workspace.standard_answers.writing?.sample_essay">
        <div v-if="workspace.standard_answers.writing.sample_essay.title_en" style="font-weight:700;margin-top:6px">
          {{ workspace.standard_answers.writing.sample_essay.title_en }}
        </div>
        <p
          v-for="para in workspace.standard_answers.writing.sample_essay.paragraphs"
          :key="para.paragraph_id"
          style="margin:6px 0"
        >
          {{ para.text_en }}
        </p>
      </template>
      <template v-else-if="part === 'translation' && workspace.standard_answers.translation?.reference_translation?.length">
        <p
          v-for="para in workspace.standard_answers.translation.reference_translation"
          :key="para.paragraph_index"
          style="margin:6px 0"
        >
          {{ para.text_en }}
        </p>
      </template>
      <div v-else style="margin-top:6px;color:var(--muted)">
        暂未生成参考答案，可前往「查看试卷答案」页面生成后自动同步对照。
      </div>
    </div>

    <div class="practice-eval-grid">
      <div class="practice-eval-box">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <strong>自我评分</strong>
          <span v-if="attempt.subjective_evaluations?.[part]?.self_eval?.updated_at" style="font-size:11px;color:var(--muted)">
            {{ formatDateTime(attempt.subjective_evaluations[part].self_eval?.updated_at) }}
          </span>
        </div>

        <label style="display:flex;align-items:center;gap:8px;font-size:13px">
          <span>自评分数（0–15）：</span>
          <input
            v-model.number="selfScore"
            type="number"
            min="0"
            max="15"
            step="0.5"
            style="width:80px;padding:4px 8px;border:1px solid var(--line);border-radius:6px"
          />
        </label>

        <div style="display:flex;flex-direction:column;gap:4px">
          <label
            v-for="dim in rubric.dimensions"
            :key="dim.key"
            style="display:flex;align-items:flex-start;gap:6px;font-size:12px;cursor:pointer"
          >
            <input v-model="checks[dim.key]" type="checkbox" style="margin-top:2px" />
            <span><strong>{{ dim.name }}</strong>：{{ dim.desc }}</span>
          </label>
        </div>

        <textarea
          v-model="selfNotes"
          rows="3"
          placeholder="记录本次自评反思、生词短语或下次改进点…"
          style="width:100%;padding:8px;border:1px solid var(--line);border-radius:6px;font-size:12px"
        />

        <div style="display:flex;justify-content:flex-end">
          <button
            type="button"
            class="secondary-button"
            :disabled="busy"
            @click="$emit('saveSelf', part, selfScore, { ...checks }, selfNotes)"
          >
            {{ busy ? '保存中…' : '保存自评' }}
          </button>
        </div>
      </div>

      <div class="practice-eval-box">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
          <strong>AI 智能批改</strong>
          <button
            type="button"
            class="primary-button"
            :disabled="aiBusy || !userAnswer().text"
            @click="$emit('runAi', part)"
          >
            {{ aiBusy ? 'AI 批改中…' : aiEval() ? '重新 AI 批改' : '一键 AI 批改' }}
          </button>
        </div>

        <div v-if="aiEval()" style="display:flex;flex-direction:column;gap:8px;font-size:12px;line-height:1.6">
          <div style="display:flex;align-items:baseline;gap:8px">
            <strong style="font-size:20px;color:var(--green)">{{ aiEval()!.score }} / 15</strong>
            <span class="practice-badge mode">{{ aiEval()!.band }}</span>
            <span style="color:var(--muted);margin-left:auto">{{ aiEval()!.model }}</span>
          </div>
          <p style="margin:0">{{ aiEval()!.summary_zh }}</p>

          <div v-if="aiEval()!.dimension_scores.length" style="display:flex;flex-direction:column;gap:4px">
            <div v-for="dim in aiEval()!.dimension_scores" :key="dim.name" style="background:#fafbf8;padding:6px 8px;border-radius:6px">
              <strong>{{ dim.name }}（{{ dim.score }}/{{ dim.max_score }}）：</strong>{{ dim.comment_zh }}
            </div>
          </div>

          <div v-if="aiEval()!.strengths.length">
            <strong>亮点：</strong>{{ aiEval()!.strengths.join('；') }}
          </div>
          <div v-if="aiEval()!.improvements.length">
            <strong>改进建议：</strong>{{ aiEval()!.improvements.join('；') }}
          </div>
          <div v-if="aiEval()!.grammar_issues.length" style="display:flex;flex-direction:column;gap:4px">
            <strong>逐句修改建议：</strong>
            <div v-for="(g, i) in aiEval()!.grammar_issues" :key="i" style="background:#fffbeb;padding:6px 8px;border-radius:6px">
              <div>原句：{{ g.original }}</div>
              <div style="color:#166534">建议：{{ g.suggestion }}</div>
              <div style="color:var(--muted)">说明：{{ g.reason_zh }}</div>
            </div>
          </div>
          <div v-if="aiEval()!.polished_version" style="background:#f4f7f1;padding:8px;border-radius:6px;white-space:pre-wrap">
            <strong>AI 润色版本：</strong>
            <div style="margin-top:4px">{{ aiEval()!.polished_version }}</div>
          </div>
        </div>
        <div v-else style="color:var(--muted);font-size:12px;line-height:1.6;padding:12px 0">
          点击右上角「一键 AI 批改」，将使用你在「模型设置」中配置的大模型，按照四六级 15 分制评分标准给出分维度得分、语法纠错与润色范文。
        </div>
      </div>
    </div>
  </section>
</template>

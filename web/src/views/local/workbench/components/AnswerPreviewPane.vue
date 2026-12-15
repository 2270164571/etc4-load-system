<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import type { AnswerMaterial, AnswerWorkspace } from '../../../../api/answer-types'
import type { Part } from '../../../../api/types'
import { answersApi } from '../../../../api/modules/answers'
import AnswerFullPreviewPane from '../../answers/components/AnswerFullPreviewPane.vue'

const props = defineProps<{
  examId: string
  parts: Part[]
  answerMode?: 'quick' | 'detailed'
}>()

const loading = ref(false)
const error = ref('')
const workspace = ref<AnswerWorkspace | null>(null)
const activeUnitId = ref<string>('all')

const filteredUnits = computed(() => {
  if (!workspace.value) return []
  return workspace.value.units.filter((u) => props.parts.includes(u.part as Part))
})

const unitTabs = computed(() => {
  const docs = workspace.value?.documents || {}
  return filteredUnits.value.map((unit: AnswerMaterial) => {
    const raw = docs[unit.id]?.result
    const content = raw && typeof raw === 'object'
      ? (raw.passages?.length && !raw.answers?.length ? raw.passages[0] : raw)
      : null
    return {
      unit,
      hasContent: Boolean(content),
    }
  })
})

const visibleUnits = computed(() => {
  if (activeUnitId.value === 'all') return filteredUnits.value
  return filteredUnits.value.filter((unit) => unit.id === activeUnitId.value)
})

async function loadWorkspace(id: string) {
  if (!id) {
    workspace.value = null
    return
  }
  loading.value = true
  error.value = ''
  activeUnitId.value = 'all'
  try {
    workspace.value = await answersApi.workspace(id)
  } catch (err) {
    error.value = (err as Error).message
    workspace.value = null
  } finally {
    loading.value = false
  }
}

watch(
  () => props.examId,
  (id) => {
    void loadWorkspace(id)
  },
  { immediate: true },
)

watch(filteredUnits, (list) => {
  if (activeUnitId.value !== 'all' && !list.some((u) => u.id === activeUnitId.value)) {
    activeUnitId.value = 'all'
  }
})
</script>

<template>
  <div class="answer-preview-pane" role="tabpanel" aria-labelledby="answer-preview-tab">
    <div v-if="!examId" class="preview-empty">
      <p>请先选择一套试卷，即可阅览所选模块的结构化答案与解析。</p>
    </div>
    <div v-else-if="!parts.length" class="preview-empty">
      <p>请在左侧勾选至少一个需要导出的模块。</p>
    </div>
    <div v-else-if="loading" class="preview-empty">
      <span class="spinner"></span>
      <p>正在加载结构化答案数据…</p>
    </div>
    <div v-else-if="error" class="preview-empty">
      <p>{{ error }}</p>
      <button type="button" class="secondary-button" @click="loadWorkspace(examId)">重试</button>
    </div>
    <template v-else>
      <div class="ans-prev-bar">
        <div class="ans-prev-tabs" role="tablist" aria-label="按所选模块切换答案">
          <button
            type="button"
            role="tab"
            :aria-selected="activeUnitId === 'all'"
            class="ans-prev-tab"
            :class="{ active: activeUnitId === 'all' }"
            @click="activeUnitId = 'all'"
          >
            全部已选模块 ({{ unitTabs.length }})
          </button>
          <button
            v-for="item in unitTabs"
            :key="item.unit.id"
            type="button"
            role="tab"
            :aria-selected="activeUnitId === item.unit.id"
            class="ans-prev-tab"
            :class="{ active: activeUnitId === item.unit.id, missing: !item.hasContent }"
            @click="activeUnitId = item.unit.id"
          >
            {{ item.unit.title }}
          </button>
        </div>
        <RouterLink :to="`/answers/${encodeURIComponent(examId)}`" class="text-button ans-prev-link">前往答案工作区 ↗</RouterLink>
      </div>

      <div v-if="!unitTabs.length" class="preview-empty">
        <p>当前勾选的模块暂无对应的答案单元。</p>
      </div>
      <AnswerFullPreviewPane
        v-else
        :exam-title="workspace?.exam.title"
        :units="visibleUnits"
        :documents="workspace?.documents"
        :mode="answerMode || 'quick'"
        :show-bar="false"
      />
    </template>
  </div>
</template>

<style scoped>
.answer-preview-pane {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: #fcfcfa;
}
.ans-prev-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--line);
  background: #f5f7f1;
  flex-wrap: wrap;
  flex-shrink: 0;
}
.ans-prev-tabs {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.ans-prev-tab {
  border: 1px solid #d5dcd0;
  background: #fff;
  color: var(--muted);
  border-radius: 999px;
  padding: 4px 11px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.ans-prev-tab.active {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.ans-prev-tab.missing:not(.active) {
  opacity: 0.72;
}
.ans-prev-link {
  font-size: 12px;
  text-decoration: none;
}
</style>

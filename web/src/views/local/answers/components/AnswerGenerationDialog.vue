<script setup lang="ts">
import { computed } from 'vue'
import Icon from '../../../../components/Icon.vue'
import type { AnswerWorkspace, AnswerGenerationSelection, AnswerMaterial } from '../../../../api/answer-types'
import { useGenerationDialog } from '../composables/useGenerationDialog'

const props = defineProps<{
  workspace: AnswerWorkspace | null
  disabled: boolean
  busy: boolean
  resetKey: string
  error?: string
}>()
const emit = defineEmits<{ generate: [selections: AnswerGenerationSelection[]]; openProgress: [] }>()
const state = useGenerationDialog(props)
const { dialog, trigger, modules, selected, selections, summary } = state

const availableCount = computed(() => modules.value.filter(m => m.available).length)
const allSelected = computed(() => availableCount.value > 0 && selected.value.length === availableCount.value)

function moduleStatus(module: AnswerMaterial): { label: string; tone: string } {
  if (!module.available) return { label: '不可用', tone: 'is-muted' }
  const doc = props.workspace?.documents[module.id]
  if (!doc) return { label: '未生成', tone: 'is-muted' }
  if (doc.stale) return { label: '原文已变', tone: 'is-amber' }
  if (doc.answer_layer === 'local') return { label: '本地修订', tone: 'is-blue' }
  return { label: '已生成', tone: 'is-green' }
}

function moduleMeta(module: AnswerMaterial): string {
  if (!module.available) return module.unavailable_reason || '缺少原文材料'
  if (module.questions.length) return `共 ${module.questions.length} 题`
  if (module.part === 'writing') return '审题思路 · 参考范文'
  if (module.part === 'translation') return '参考译文 · 逐句解析'
  return '整篇解析'
}

function submit() {
  if (selections.value.length && !props.disabled) emit('generate', selections.value)
}
</script>

<template>
  <button
    ref="trigger"
    class="primary-button"
    :disabled="disabled && !busy"
    aria-haspopup="dialog"
    :aria-controls="busy ? 'answer-progress-dialog' : 'answer-generation-dialog'"
    :aria-busy="busy"
    @click="busy ? emit('openProgress') : state.open()"
  >
    <span v-if="busy" class="spinner" aria-hidden="true"></span>
    <Icon v-else name="plus" />{{ busy ? '查看生成进度' : '重新生成答案' }}
  </button>

  <Teleport to="body">
    <dialog
      ref="dialog"
      id="answer-generation-dialog"
      class="answer-generation-dialog"
      aria-labelledby="answer-generation-title"
      @cancel.prevent="state.close"
      @click="state.backdrop"
    >
      <form @submit.prevent="submit">
        <header class="answer-generation-dialog-heading">
          <div>
            <span class="answer-generation-eyebrow">ANSWER GENERATION</span>
            <h2 id="answer-generation-title">重新生成答案</h2>
          </div>
          <button type="button" class="icon-button" aria-label="关闭模块选择" @click="state.close">
            <Icon name="close" />
          </button>
        </header>

        <div class="answer-generation-dialog-body">
          <div class="answer-generation-toolbar">
            <p class="answer-generation-help">勾选要重新生成的模块，将更新对应模块的答案与解析。</p>
            <div class="answer-generation-actions">
              <button
                type="button"
                class="secondary-button answer-generation-chip-btn"
                :disabled="!availableCount || allSelected"
                @click="state.selectAll"
              >
                全选可用
              </button>
              <button
                type="button"
                class="secondary-button answer-generation-chip-btn"
                :disabled="!selected.length"
                @click="state.clear"
              >
                清空
              </button>
            </div>
          </div>

          <fieldset class="answer-generation-modules">
            <legend class="sr-only">选择要重新生成的模块</legend>
            <label
              v-for="module in modules"
              :key="module.id"
              class="answer-generation-card"
              :class="{
                'is-selected': selected.includes(module.id),
                'is-unavailable': !module.available,
              }"
            >
              <input
                v-model="selected"
                type="checkbox"
                :value="module.id"
                :disabled="!module.available"
                :aria-describedby="!module.available ? `generation-unavailable-${module.id}` : undefined"
              />
              <span class="answer-generation-card-body">
                <span class="answer-generation-card-top">
                  <strong class="answer-generation-card-title">{{ module.title }}</strong>
                  <span class="answer-generation-pill" :class="moduleStatus(module).tone">
                    {{ moduleStatus(module).label }}
                  </span>
                </span>
                <small :id="!module.available ? `generation-unavailable-${module.id}` : undefined" class="answer-generation-card-meta">
                  {{ moduleMeta(module) }}
                </small>
              </span>
            </label>
          </fieldset>
        </div>

        <footer class="answer-generation-dialog-footer">
          <p class="answer-generation-summary" role="status" aria-live="polite">
            <span class="answer-generation-count">{{ selections.length }}</span>
            <span>{{ summary }}</span>
          </p>
          <div class="answer-generation-footer-btns">
            <button type="button" class="secondary-button" @click="state.close">取消</button>
            <button class="primary-button" type="submit" :disabled="!selections.length || disabled">
              <Icon name="check" />{{ disabled && !busy ? '正在提交…' : '重新生成所选模块' }}
            </button>
          </div>
        </footer>
      </form>
    </dialog>
  </Teleport>
</template>

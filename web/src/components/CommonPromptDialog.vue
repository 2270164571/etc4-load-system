<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from 'vue'
import Icon from './Icon.vue'

export type PromptTone = 'info' | 'success' | 'warn' | 'error' | 'confirm'
export type PromptButtonVariant = 'primary' | 'secondary' | 'danger'

export interface PromptDialogButton {
  key?: string
  label: string
  variant?: PromptButtonVariant
  disabled?: boolean
  closeOnClick?: boolean
  onClick?: () => void | Promise<void>
}

const props = withDefaults(
  defineProps<{
    open: boolean
    title: string
    message?: string
    tone?: PromptTone
    buttons?: PromptDialogButton[]
    closable?: boolean
    closeOnBackdrop?: boolean
    closeAriaLabel?: string
    width?: string
  }>(),
  {
    message: '',
    tone: 'info',
    buttons: () => [],
    closable: true,
    closeOnBackdrop: true,
    closeAriaLabel: '关闭提示',
    width: '440px',
  },
)

const emit = defineEmits<{
  'update:open': [value: boolean]
  close: []
  action: [button: PromptDialogButton, index: number]
}>()

const dialog = ref<HTMLDialogElement | null>(null)
const titleId = useId()

const iconName = computed(() => {
  switch (props.tone) {
    case 'success':
      return 'check'
    case 'confirm':
      return 'help'
    case 'info':
      return 'info'
    default:
      return 'alert'
  }
})

const resolvedButtons = computed<PromptDialogButton[]>(() => {
  if (props.buttons && props.buttons.length > 0) {
    return props.buttons
  }
  return [{ key: 'ok', label: '知道了', variant: 'primary' }]
})

function buttonClass(variant?: PromptButtonVariant): string {
  if (variant === 'secondary') return 'secondary-button'
  if (variant === 'danger') return 'danger-button'
  return 'primary-button'
}

watch(
  () => props.open,
  async isOpen => {
    await nextTick()
    const el = dialog.value
    if (!el) return
    if (isOpen) {
      if (!el.open) el.showModal()
    } else if (el.open) {
      el.close()
    }
  },
  { immediate: true },
)

function requestClose() {
  if (!props.closable) return
  if (dialog.value?.open) {
    dialog.value.close()
  }
  emit('update:open', false)
  emit('close')
}

function handleCancel() {
  if (!props.closable) return
  requestClose()
}

function handleBackdrop(event: MouseEvent) {
  if (!props.closable || !props.closeOnBackdrop) return
  const el = dialog.value
  if (!el || event.target !== el) return
  const rect = el.getBoundingClientRect()
  if (
    event.clientX < rect.left ||
    event.clientX > rect.right ||
    event.clientY < rect.top ||
    event.clientY > rect.bottom
  ) {
    requestClose()
  }
}

async function handleButtonClick(button: PromptDialogButton, index: number) {
  if (button.disabled) return
  emit('action', button, index)
  if (button.closeOnClick !== false) {
    if (dialog.value?.open) {
      dialog.value.close()
    }
    emit('update:open', false)
  }
  if (button.onClick) {
    await button.onClick()
  }
}
</script>

<template>
  <dialog
    ref="dialog"
    class="common-prompt-dialog"
    :style="width ? { width: `min(${width}, calc(100vw - 32px))` } : undefined"
    :aria-labelledby="titleId"
    @cancel.prevent="handleCancel"
    @click="handleBackdrop"
  >
    <div v-if="open" class="common-prompt-box">
      <header class="common-prompt-head">
        <div class="common-prompt-title-wrap">
          <span class="common-prompt-icon" :class="`is-${tone}`" aria-hidden="true">
            <Icon :name="iconName" />
          </span>
          <h2 :id="titleId">{{ title }}</h2>
        </div>
        <button
          v-if="closable"
          type="button"
          class="icon-button"
          :aria-label="closeAriaLabel"
          @click="requestClose"
        >
          <Icon name="close" />
        </button>
      </header>

      <div class="common-prompt-body">
        <slot>
          <p>{{ message }}</p>
        </slot>
      </div>

      <footer class="common-prompt-foot">
        <slot name="footer">
          <button
            v-for="(btn, idx) in resolvedButtons"
            :key="btn.key ?? `${btn.label}-${idx}`"
            type="button"
            :class="buttonClass(btn.variant)"
            :disabled="btn.disabled"
            @click="handleButtonClick(btn, idx)"
          >
            {{ btn.label }}
          </button>
        </slot>
      </footer>
    </div>
  </dialog>
</template>

<style scoped>
.common-prompt-dialog {
  width: min(440px, calc(100vw - 32px));
  margin: auto;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--paper);
  color: var(--ink);
  box-shadow: 0 20px 60px rgba(24, 60, 52, 0.24);
  overflow: hidden;
}
.common-prompt-dialog::backdrop {
  background: rgba(24, 60, 52, 0.36);
  backdrop-filter: blur(2px);
}
.common-prompt-box {
  display: flex;
  flex-direction: column;
}
.common-prompt-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 15px 20px;
  border-bottom: 1px solid var(--line);
  background: #faf9f4;
}
.common-prompt-title-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.common-prompt-icon {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}
.common-prompt-icon svg {
  width: 16px;
  height: 16px;
}
.common-prompt-icon.is-success {
  background: #e1efe5;
  color: #1f5c43;
}
.common-prompt-icon.is-warn {
  background: #fdf3dc;
  color: #9a5d14;
}
.common-prompt-icon.is-error {
  background: #fdecec;
  color: #992626;
}
.common-prompt-icon.is-info {
  background: #e6eff6;
  color: #24577a;
}
.common-prompt-icon.is-confirm {
  background: #eef2e7;
  color: #355842;
}
.common-prompt-head h2 {
  margin: 0;
  font: 600 17px/1.35 'SimSun', 'Songti SC', serif;
  color: var(--ink);
}
.common-prompt-body {
  padding: 18px 20px;
  max-height: 55dvh;
  overflow: auto;
}
.common-prompt-body p {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.7;
  color: var(--ink);
  white-space: pre-wrap;
  word-break: break-word;
}
.common-prompt-foot {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 10px;
  padding: 12px 20px;
  border-top: 1px solid var(--line);
  background: #faf9f4;
}
.common-prompt-foot button {
  padding: 8px 16px;
  font-size: 13px;
}
.common-prompt-foot .danger-button {
  border: 0;
  background: #a62b2b;
  color: #fff;
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  white-space: nowrap;
  flex-shrink: 0;
}
.common-prompt-foot .danger-button:hover:not(:disabled) {
  background: #871f1f;
}
</style>

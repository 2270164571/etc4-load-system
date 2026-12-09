<script setup lang="ts">
import CommonPromptDialog, { type PromptDialogButton } from './CommonPromptDialog.vue'
import { useFeedbackPopup } from '../composables/useFeedbackPopup'

const { currentPopup, closePopup } = useFeedbackPopup()

function handleAction(button: PromptDialogButton, index: number) {
  if (button.closeOnClick === false) return
  closePopup(button.key ?? button.label ?? String(index))
}
</script>

<template>
  <CommonPromptDialog
    :open="Boolean(currentPopup)"
    :tone="currentPopup?.tone"
    :title="currentPopup?.title ?? ''"
    :message="currentPopup?.message ?? ''"
    :buttons="currentPopup?.buttons"
    :closable="currentPopup?.closable"
    :close-on-backdrop="currentPopup?.closeOnBackdrop"
    :width="currentPopup?.width"
    @close="closePopup(null)"
    @action="handleAction"
  />
</template>

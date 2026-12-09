import { ref } from 'vue'
import type {
  PromptButtonVariant,
  PromptDialogButton,
  PromptTone,
} from '../components/CommonPromptDialog.vue'

export type FeedbackTone = PromptTone
export type PopupButtonVariant = PromptButtonVariant
export type PopupButton = PromptDialogButton

export interface FeedbackPopupAction {
  label: string
  onClick: () => void | Promise<void>
}

export interface FeedbackPopupOptions {
  tone?: FeedbackTone
  title: string
  message: string
  buttons?: PopupButton[]
  closable?: boolean
  closeOnBackdrop?: boolean
  width?: string
}

export interface ConfirmPopupOptions {
  title?: string
  message: string
  tone?: FeedbackTone
  confirmText?: string
  cancelText?: string
  confirmVariant?: PopupButtonVariant
  closable?: boolean
  closeOnBackdrop?: boolean
  width?: string
}

export interface ChoicePopupOptions {
  title: string
  message: string
  tone?: FeedbackTone
  buttons: PopupButton[]
  closable?: boolean
  closeOnBackdrop?: boolean
  width?: string
}

export interface FeedbackPopupState {
  tone: FeedbackTone
  title: string
  message: string
  buttons: PopupButton[]
  closable: boolean
  closeOnBackdrop: boolean
  width?: string
}

const currentPopup = ref<FeedbackPopupState | null>(null)
const popupSeq = ref(0)
let activeResolver: ((result: string | null) => void) | null = null

function settleActive(result: string | null) {
  if (!activeResolver) return
  const resolve = activeResolver
  activeResolver = null
  resolve(result)
}

export function openPopup(options: FeedbackPopupOptions): Promise<string | null> {
  if (!options.message.trim()) return Promise.resolve(null)
  settleActive(null)

  const buttons: PopupButton[] =
    options.buttons && options.buttons.length > 0
      ? options.buttons
      : [{ key: 'ok', label: '知道了', variant: 'primary' }]

  currentPopup.value = {
    tone: options.tone ?? 'info',
    title: options.title,
    message: options.message,
    buttons,
    closable: options.closable ?? true,
    closeOnBackdrop: options.closeOnBackdrop ?? true,
    width: options.width,
  }
  popupSeq.value += 1

  return new Promise<string | null>(resolve => {
    activeResolver = resolve
  })
}

export function showPopup(
  tone: FeedbackTone,
  title: string,
  message: string,
  actionOrButtons?: FeedbackPopupAction | PopupButton[],
): Promise<string | null> {
  let buttons: PopupButton[] | undefined
  if (Array.isArray(actionOrButtons)) {
    buttons = actionOrButtons
  } else if (actionOrButtons) {
    buttons = [
      {
        key: 'action',
        label: actionOrButtons.label,
        variant: 'secondary',
        onClick: actionOrButtons.onClick,
      },
      { key: 'ok', label: '知道了', variant: 'primary' },
    ]
  }
  return openPopup({ tone, title, message, buttons })
}

export function showInfo(
  title: string,
  message: string,
  actionOrButtons?: FeedbackPopupAction | PopupButton[],
): Promise<string | null> {
  return showPopup('info', title, message, actionOrButtons)
}

export function showSuccess(
  title: string,
  message: string,
  actionOrButtons?: FeedbackPopupAction | PopupButton[],
): Promise<string | null> {
  return showPopup('success', title, message, actionOrButtons)
}

export function showWarn(
  title: string,
  message: string,
  actionOrButtons?: FeedbackPopupAction | PopupButton[],
): Promise<string | null> {
  return showPopup('warn', title, message, actionOrButtons)
}

export function showError(
  title: string,
  message: string,
  actionOrButtons?: FeedbackPopupAction | PopupButton[],
): Promise<string | null> {
  return showPopup('error', title, message, actionOrButtons)
}

export async function showConfirm(options: ConfirmPopupOptions | string): Promise<boolean> {
  const opts = typeof options === 'string' ? { message: options } : options
  const result = await openPopup({
    tone: opts.tone ?? 'confirm',
    title: opts.title ?? '确认操作',
    message: opts.message,
    closable: opts.closable ?? true,
    closeOnBackdrop: opts.closeOnBackdrop ?? false,
    width: opts.width,
    buttons: [
      { key: 'cancel', label: opts.cancelText ?? '取消', variant: 'secondary' },
      {
        key: 'confirm',
        label: opts.confirmText ?? '确认',
        variant: opts.confirmVariant ?? 'primary',
      },
    ],
  })
  return result === 'confirm'
}

export function showChoice(options: ChoicePopupOptions): Promise<string | null> {
  return openPopup({
    tone: options.tone ?? 'confirm',
    title: options.title,
    message: options.message,
    buttons: options.buttons,
    closable: options.closable ?? true,
    closeOnBackdrop: options.closeOnBackdrop ?? false,
    width: options.width,
  })
}

export function closePopup(result: string | null = null) {
  currentPopup.value = null
  settleActive(result)
}

export function useFeedbackPopup() {
  return {
    currentPopup,
    popupSeq,
    openPopup,
    showPopup,
    showInfo,
    showSuccess,
    showWarn,
    showError,
    showConfirm,
    showChoice,
    closePopup,
  }
}

import { computed, ref, watch } from 'vue'
import type { AnswerMaterial } from '../../../../../api/answer-types'
import type { CommunityPatchDetail, CommunityPatchItem } from '../../../../../api/community-types'
import type { Part } from '../../../../../api/types'
import { communityApi } from '../../../../../api/modules/community'
import { showConfirm, showError, showSuccess } from '../../../../../composables/useFeedbackPopup'

export function usePartPatches(
  getExamId: () => string | null,
  getActivePart: () => Part,
  onWorkspaceChanged?: () => Promise<void> | void,
  getActiveAnswerUnit?: () => AnswerMaterial | null,
) {
  const allExamPatches = ref<CommunityPatchItem[]>([])
  const loading = ref(false)
  const busy = ref(false)
  const error = ref('')
  const notice = ref('')
  const activeDetail = ref<CommunityPatchDetail | null>(null)
  const detailLoading = ref(false)

  watch(error, msg => {
    if (!msg) return
    showError('社区补丁操作失败', msg)
    error.value = ''
  })

  watch(notice, msg => {
    if (!msg) return
    showSuccess('社区补丁操作完成', msg)
    notice.value = ''
  })

  const isExamPatch = (item: CommunityPatchItem) => !item.patch_kind || item.patch_kind === 'exam_patch'
  const isAnswerPatch = (item: CommunityPatchItem) => item.patch_kind === 'answer_patch'

  const partPatches = computed(() => {
    const part = getActivePart()
    return allExamPatches.value.filter(item => isExamPatch(item) && item.changed_parts.includes(part))
  })

  const partPatchCount = computed(() => partPatches.value.length)

  const answerPatches = computed(() => {
    const unit = getActiveAnswerUnit?.() ?? null
    const list = allExamPatches.value.filter(isAnswerPatch)
    if (!unit) return list
    return list.filter(item => {
      if (item.changed_answer_units?.length) {
        return item.changed_answer_units.includes(unit.id)
      }
      return item.changed_parts.includes(unit.part)
    })
  })

  const answerPatchCount = computed(() => answerPatches.value.length)

  async function loadExamPatches(explicitExamId?: string) {
    const examId = explicitExamId ?? getExamId()
    if (!examId) {
      allExamPatches.value = []
      activeDetail.value = null
      return
    }
    loading.value = true
    error.value = ''
    try {
      const res = await communityApi.listPatches({ exam_id: examId })
      allExamPatches.value = res.items
      if (activeDetail.value) {
        const stillExists = res.items.some(item => item.patch_id === activeDetail.value?.patch_id)
        if (!stillExists) activeDetail.value = null
      }
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      loading.value = false
    }
  }

  async function openDetail(patchId: string) {
    if (activeDetail.value?.patch_id === patchId) {
      activeDetail.value = null
      return
    }
    detailLoading.value = true
    error.value = ''
    notice.value = ''
    try {
      activeDetail.value = await communityApi.getPatch(patchId)
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      detailLoading.value = false
    }
  }

  async function applyPartPatch(patchId: string, confirmOverwrite = false) {
    const part = getActivePart()
    await applyPatchForParts(patchId, [part], `已将补丁 ${patchId} 应用至当前板块。`, confirmOverwrite)
  }

  async function applyAnswerPatch(patchId: string, confirmOverwrite = false) {
    const unit = getActiveAnswerUnit?.() ?? null
    const parts = unit ? [unit.part] : undefined
    await applyPatchForParts(patchId, parts, `已将答案补丁 ${patchId} 应用至当前题型。`, confirmOverwrite)
  }

  async function applyPatchForParts(
    patchId: string,
    parts: Part[] | undefined,
    successMsg: string,
    confirmOverwrite = false,
  ) {
    busy.value = true
    error.value = ''
    notice.value = ''
    try {
      await communityApi.applyPatch(patchId, {
        parts,
        confirm_overwrite: confirmOverwrite,
      })
      notice.value = successMsg
      window.dispatchEvent(new Event('exam-catalogue-changed'))
      await loadExamPatches()
      activeDetail.value = await communityApi.getPatch(patchId)
      if (onWorkspaceChanged) await onWorkspaceChanged()
    } catch (e) {
      const typed = e as Error & { status?: number }
      if (typed.status === 409 && !confirmOverwrite) {
        if (
          await showConfirm({
            title: '覆盖本地修改',
            message: `${typed.message}\n\n是否确认覆盖现有本地修改？`,
            tone: 'warn',
            confirmText: '确认覆盖',
            confirmVariant: 'danger',
          })
        ) {
          await applyPatchForParts(patchId, parts, successMsg, true)
        }
      } else {
        error.value = typed.message
      }
    } finally {
      busy.value = false
    }
  }

  async function revertPatch(patchId: string) {
    busy.value = true
    error.value = ''
    notice.value = ''
    try {
      await communityApi.revertPatch(patchId)
      notice.value = `已撤销补丁 ${patchId} 并还原官方基线。`
      window.dispatchEvent(new Event('exam-catalogue-changed'))
      await loadExamPatches()
      activeDetail.value = await communityApi.getPatch(patchId)
      if (onWorkspaceChanged) await onWorkspaceChanged()
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      busy.value = false
    }
  }

  watch(getActivePart, newPart => {
    notice.value = ''
    error.value = ''
    if (activeDetail.value && !activeDetail.value.changed_parts.includes(newPart)) {
      activeDetail.value = null
    }
  })

  return {
    allExamPatches,
    partPatches,
    partPatchCount,
    answerPatches,
    answerPatchCount,
    loading,
    busy,
    error,
    notice,
    activeDetail,
    detailLoading,
    loadExamPatches,
    openDetail,
    applyPartPatch,
    applyAnswerPatch,
    revertPatch,
  }
}

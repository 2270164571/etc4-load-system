import { computed, onUnmounted, ref, watch, type Ref } from 'vue'
import type { AnswerMaterial, Evidence } from '../../../../api/answer-types'

export function useAnswerLayout(unit: Ref<AnswerMaterial | null>, locateMaterial: (evidence: Evidence) => void) {
  const focused = ref(false)
  const questionVisibility = ref<'auto' | 'shown' | 'hidden'>('auto')
  const landscapeQuery = window.matchMedia('(max-height:500px) and (min-width:701px)')
  const landscape = ref(landscapeQuery.matches)
  const updateLandscape = () => { landscape.value = landscapeQuery.matches }
  landscapeQuery.addEventListener('change', updateLandscape)
  onUnmounted(() => landscapeQuery.removeEventListener('change', updateLandscape))
  const collapsed = computed(() => focused.value || questionVisibility.value === 'hidden' || (landscape.value && questionVisibility.value === 'auto'))

  function toggleQuestion() {
    const wasCollapsed = collapsed.value
    focused.value = false
    questionVisibility.value = wasCollapsed ? 'shown' : 'hidden'
  }

  function locate(evidence: Evidence) {
    focused.value = false
    locateMaterial(evidence)
  }

  watch(() => unit.value?.id, () => { questionVisibility.value = 'auto' })
  return { focused, collapsed, toggleQuestion, locate }
}

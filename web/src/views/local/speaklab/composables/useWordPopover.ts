import { ref } from 'vue'
import { speaklabApi } from '../../../../api/modules/speaklab'
import type { WordLookupResult } from '../types'
import { speakEnglishFast, lookupWordLocally } from '../utils/speechUtils'

export function useWordPopover() {
  const open = ref(false)
  const loading = ref(false)
  const result = ref<WordLookupResult | null>(null)
  const anchorRect = ref<{ left: number; top: number; bottom: number; width: number } | null>(null)
  const wordCache = new Map<string, WordLookupResult>()

  let activeAudio: HTMLAudioElement | null = null

  function stopWordAudio() {
    if (activeAudio) {
      activeAudio.onended = null
      activeAudio.onerror = null
      activeAudio.pause()
      activeAudio.removeAttribute('src')
      activeAudio = null
    }
  }

  function pronounceBrowser(word: string) {
    stopWordAudio()
    speakEnglishFast(word, { rate: 0.94 })
  }

  function playAudioUrl(word: string, audioUrl: string) {
    stopWordAudio()
    try {
      window.speechSynthesis?.cancel()
    } catch {
      // ignore
    }
    const audio = new Audio(audioUrl)
    activeAudio = audio
    audio.onended = () => {
      if (activeAudio === audio) activeAudio = null
    }
    audio.onerror = () => {
      if (activeAudio === audio) pronounceBrowser(word)
    }
    audio.play().catch((err) => {
      if (err instanceof DOMException && err.name === 'AbortError') return
      pronounceBrowser(word)
    })
  }

  async function pronounceWord(word: string, audioUrl?: string) {
    if (audioUrl) {
      playAudioUrl(word, audioUrl)
      return
    }
    const key = word.replace(/^[^A-Za-z0-9]+|[^A-Za-z0-9]+$/g, '').toLowerCase()
    if (!key) {
      pronounceBrowser(word)
      return
    }
    try {
      const gen = await speaklabApi.generateWordAudio(key)
      if (gen.ready && gen.audioUrl) {
        const cached = wordCache.get(key)
        if (cached) {
          const updated: WordLookupResult = {
            ...cached,
            hasAudio: true,
            audioSizeBytes: gen.sizeBytes,
            audioDurationSec: gen.durationSec,
            audioUrl: gen.audioUrl,
          }
          wordCache.set(key, updated)
          if (result.value?.word.toLowerCase() === key) {
            result.value = updated
          }
        } else if (result.value?.word.toLowerCase() === key) {
          result.value = {
            ...result.value,
            hasAudio: true,
            audioSizeBytes: gen.sizeBytes,
            audioDurationSec: gen.durationSec,
            audioUrl: gen.audioUrl,
          }
        }
        playAudioUrl(word, gen.audioUrl)
        return
      }
    } catch {
      // fallback to browser speech
    }
    pronounceBrowser(word)
  }

  async function openWord(rawWord: string, el: HTMLElement, contextSentence = '', speechId = '') {
    const clean = rawWord.replace(/^[^A-Za-z'-]+|[^A-Za-z'-]+$/g, '')
    if (!clean) return

    const rect = el.getBoundingClientRect()
    anchorRect.value = {
      left: rect.left,
      top: rect.top,
      bottom: rect.bottom,
      width: rect.width,
    }
    open.value = true

    const key = clean.toLowerCase()
    const cached = wordCache.get(key)
    if (cached) {
      result.value = cached
      loading.value = false
      void pronounceWord(clean, cached.audioUrl)
      return
    }

    loading.value = true
    try {
      const lookup = await speaklabApi.lookupWord(clean, contextSentence, false, speechId)
      wordCache.set(key, lookup)
      result.value = lookup
      void pronounceWord(clean, lookup.audioUrl)
    } catch {
      const fallback = lookupWordLocally(clean)
      wordCache.set(key, fallback)
      result.value = fallback
      void pronounceWord(clean)
    } finally {
      loading.value = false
    }
  }

  function close() {
    open.value = false
  }

  function clearCache() {
    wordCache.clear()
  }

  return {
    open,
    loading,
    result,
    anchorRect,
    openWord,
    pronounceWord,
    close,
    clearCache,
  }
}

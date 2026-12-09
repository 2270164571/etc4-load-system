import { computed, onBeforeUnmount, ref } from 'vue'
import { speaklabApi } from '../../../../api/modules/speaklab'
import type { PlayMode, RepeatCount } from '../types'
import { AUDIO_BAND_COUNT, createSilentBands, sampleAnalyserAudio } from '../utils/audioMetrics'

export function estimateSentenceDuration(text: string): number {
  const words = text.trim().split(/\s+/).filter(Boolean).length
  return Math.max(2.4, Math.min(18, Number((words / 2.55).toFixed(1))))
}

export function useAudioPlayer() {
  const isPlaying = ref(false)
  const playEnergy = ref(0)
  const playBands = ref<number[]>(createSilentBands())
  const progressRatio = ref(0)
  const durationSec = ref(4.0)

  const currentTimeSec = computed(() => durationSec.value * progressRatio.value)

  let cancelToken = 0
  let energyRaf: number | null = null
  let waitTimer: ReturnType<typeof setTimeout> | null = null
  let activeAudio: HTMLAudioElement | null = null
  let playerAudioCtx: AudioContext | null = null
  let activeSourceNode: MediaElementAudioSourceNode | null = null
  let activeAnalyser: AnalyserNode | null = null
  let freqBuf: Uint8Array<ArrayBuffer> | null = null
  let timeBuf: Uint8Array<ArrayBuffer> | null = null
  let synthStartTime = 0
  let synthStartRatio = 0
  let synthRate = 1.0
  let speechBoundaryPulse = 0
  let speechBoundarySeed = 1

  function ensurePlayerAudioContext(): AudioContext | null {
    if (typeof window === 'undefined') return null
    if (!playerAudioCtx) {
      const Ctx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (!Ctx) return null
      playerAudioCtx = new Ctx()
    }
    if (playerAudioCtx.state === 'suspended') {
      playerAudioCtx.resume().catch(() => {})
    }
    return playerAudioCtx
  }

  function disconnectAnalyser() {
    if (activeSourceNode) {
      try {
        activeSourceNode.disconnect()
      } catch {
        // ignore
      }
      activeSourceNode = null
    }
    if (activeAnalyser) {
      try {
        activeAnalyser.disconnect()
      } catch {
        // ignore
      }
      activeAnalyser = null
    }
    freqBuf = null
    timeBuf = null
  }

  function setSentenceText(text: string, knownDurationSec?: number | null, resetProgress = true) {
    durationSec.value =
      knownDurationSec && Number.isFinite(knownDurationSec) && knownDurationSec > 0
        ? knownDurationSec
        : estimateSentenceDuration(text)
    if (!isPlaying.value && resetProgress) {
      progressRatio.value = 0
    }
  }

  function seekTo(ratio: number) {
    const clamped = Math.max(0, Math.min(1, ratio))
    progressRatio.value = clamped
    if (activeAudio && Number.isFinite(activeAudio.duration) && activeAudio.duration > 0) {
      activeAudio.currentTime = clamped * activeAudio.duration
    } else if (isPlaying.value) {
      synthStartRatio = clamped
      synthStartTime = performance.now()
    }
  }

  function clearEnergy() {
    playEnergy.value = 0
    playBands.value = createSilentBands()
    speechBoundaryPulse = 0
  }

  function stopEnergyLoop() {
    if (energyRaf !== null) {
      cancelAnimationFrame(energyRaf)
      energyRaf = null
    }
    clearEnergy()
  }

  function startProgressLoop(useAudioElement: boolean) {
    stopEnergyLoop()
    const tick = (t: number) => {
      if (!isPlaying.value) {
        clearEnergy()
        return
      }

      if (useAudioElement) {
        if (activeAudio && Number.isFinite(activeAudio.duration) && activeAudio.duration > 0) {
          durationSec.value = activeAudio.duration
          progressRatio.value = Math.max(0, Math.min(1, activeAudio.currentTime / activeAudio.duration))
        }
        if (activeAnalyser && freqBuf && timeBuf && activeAudio && !activeAudio.paused) {
          const sample = sampleAnalyserAudio(activeAnalyser, freqBuf, timeBuf, 4.2)
          playEnergy.value = sample.energy
          playBands.value = sample.bands
        } else {
          clearEnergy()
        }
      } else {
        const elapsedSec = (t - synthStartTime) / 1000
        const expected = Math.max(0.8, durationSec.value / Math.max(0.5, synthRate))
        progressRatio.value = Math.max(0, Math.min(0.99, synthStartRatio + elapsedSec / expected))

        // Browser speechSynthesis fallback: react strictly to real word boundary events + exponential decay
        speechBoundaryPulse *= 0.88
        if (speechBoundaryPulse < 0.02) speechBoundaryPulse = 0
        playEnergy.value = speechBoundaryPulse
        if (speechBoundaryPulse > 0) {
          const bands = new Array<number>(AUDIO_BAND_COUNT)
          for (let i = 0; i < AUDIO_BAND_COUNT; i++) {
            const shape = 0.45 + 0.55 * Math.abs(Math.sin(speechBoundarySeed * 1.7 + i * 0.65))
            bands[i] = Math.min(1, speechBoundaryPulse * shape)
          }
          playBands.value = bands
        } else {
          playBands.value = createSilentBands()
        }
      }

      energyRaf = requestAnimationFrame(tick)
    }
    energyRaf = requestAnimationFrame(tick)
  }

  function stop(resetProgress = false) {
    cancelToken++
    if (waitTimer !== null) {
      clearTimeout(waitTimer)
      waitTimer = null
    }
    disconnectAnalyser()
    if (activeAudio) {
      activeAudio.pause()
      activeAudio.src = ''
      activeAudio = null
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
    isPlaying.value = false
    stopEnergyLoop()
    if (resetProgress) {
      progressRatio.value = 0
    }
  }

  function playBackendAudio(
    url: string,
    rate: number,
    token: number,
    startRatio: number,
    onDurationResolved?: (sec: number) => void,
  ): Promise<boolean | 'fallback'> {
    return new Promise((resolve) => {
      if (token !== cancelToken) {
        resolve(false)
        return
      }
      disconnectAnalyser()
      const audio = new Audio(url)
      audio.playbackRate = Math.max(0.5, Math.min(1.5, rate))
      activeAudio = audio

      const ctx = ensurePlayerAudioContext()
      if (ctx) {
        try {
          const source = ctx.createMediaElementSource(audio)
          const analyser = ctx.createAnalyser()
          analyser.fftSize = 128
          analyser.smoothingTimeConstant = 0.55
          source.connect(analyser)
          analyser.connect(ctx.destination)
          activeSourceNode = source
          activeAnalyser = analyser
          freqBuf = new Uint8Array(analyser.frequencyBinCount)
          timeBuf = new Uint8Array(analyser.frequencyBinCount)
        } catch {
          disconnectAnalyser()
        }
      }

      audio.onloadedmetadata = () => {
        if (Number.isFinite(audio.duration) && audio.duration > 0) {
          durationSec.value = audio.duration
          onDurationResolved?.(audio.duration)
          if (startRatio > 0 && startRatio < 0.995) {
            audio.currentTime = startRatio * audio.duration
          }
        }
      }
      audio.onended = () => {
        disconnectAnalyser()
        if (activeAudio === audio) activeAudio = null
        clearEnergy()
        if (token === cancelToken) {
          progressRatio.value = 1
        }
        resolve(token === cancelToken)
      }
      audio.onerror = () => {
        disconnectAnalyser()
        if (activeAudio === audio) activeAudio = null
        clearEnergy()
        resolve('fallback')
      }
      startProgressLoop(true)
      audio.play().catch(() => {
        disconnectAnalyser()
        if (activeAudio === audio) activeAudio = null
        clearEnergy()
        resolve('fallback')
      })
    })
  }

  function speakBrowserOnce(text: string, rate: number, token: number, startRatio: number): Promise<boolean> {
    return new Promise((resolve) => {
      if (token !== cancelToken) {
        resolve(false)
        return
      }
      synthRate = Math.max(0.5, Math.min(1.5, rate))
      synthStartRatio = startRatio
      synthStartTime = performance.now()
      speechBoundaryPulse = 0.72
      startProgressLoop(false)

      if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
        const approxMs = Math.max(1200, (durationSec.value * (1 - startRatio) * 1000) / synthRate)
        waitTimer = globalThis.setTimeout(() => {
          if (token === cancelToken) progressRatio.value = 1
          resolve(token === cancelToken)
        }, approxMs)
        return
      }

      window.speechSynthesis.cancel()
      const utter = new SpeechSynthesisUtterance(text)
      utter.lang = 'en-US'
      utter.rate = synthRate
      utter.onboundary = (ev) => {
        if (token === cancelToken) {
          speechBoundarySeed = ev.charIndex || speechBoundarySeed + 1
          speechBoundaryPulse = 0.92
        }
      }
      utter.onend = () => {
        clearEnergy()
        if (token === cancelToken) progressRatio.value = 1
        resolve(token === cancelToken)
      }
      utter.onerror = () => {
        clearEnergy()
        resolve(false)
      }
      window.speechSynthesis.speak(utter)
    })
  }

  function sleep(ms: number, token: number): Promise<boolean> {
    return new Promise((resolve) => {
      waitTimer = globalThis.setTimeout(() => resolve(token === cancelToken), ms)
    })
  }

  async function playSentence(
    text: string,
    rate: number,
    repeats: RepeatCount,
    options?: {
      speechId?: string
      sentenceId?: string
      knownDurationSec?: number | null
      mode?: PlayMode
      shouldContinue?: () => boolean
      onDurationResolved?: (sec: number) => void
      onSentenceDone?: () => void
    },
  ) {
    const resumeRatio = progressRatio.value >= 0.995 ? 0 : progressRatio.value
    stop(false)
    ensurePlayerAudioContext()
    durationSec.value =
      options?.knownDurationSec && Number.isFinite(options.knownDurationSec) && options.knownDurationSec > 0
        ? options.knownDurationSec
        : estimateSentenceDuration(text)
    const token = ++cancelToken
    isPlaying.value = true

    const ttsUrl =
      options?.speechId && options?.sentenceId
        ? speaklabApi.sentenceTtsUrl(options.speechId, options.sentenceId, true)
        : null

    let useBrowserFallback = !ttsUrl
    const maxLoops = repeats === 'infinite' ? Number.POSITIVE_INFINITY : repeats

    for (let i = 0; i < maxLoops; i++) {
      const startRatio = i === 0 ? resumeRatio : 0
      progressRatio.value = startRatio

      let ok = false
      if (!useBrowserFallback && ttsUrl) {
        const res = await playBackendAudio(ttsUrl, rate, token, startRatio, options?.onDurationResolved)
        if (res === 'fallback') {
          useBrowserFallback = true
          ok = await speakBrowserOnce(text, rate, token, startRatio)
        } else {
          ok = res
        }
      } else {
        ok = await speakBrowserOnce(text, rate, token, startRatio)
      }
      if (!ok) return

      if (i + 1 < maxLoops) {
        clearEnergy()
        const gapOk = await sleep(750, token)
        if (!gapOk) return
      }
    }

    if (token !== cancelToken) return
    isPlaying.value = false
    stopEnergyLoop()

    const shouldContinue = options?.shouldContinue ? options.shouldContinue() : options?.mode === 'continuous'
    if (shouldContinue) {
      options?.onSentenceDone?.()
    }
  }

  onBeforeUnmount(() => {
    stop(false)
    if (playerAudioCtx) {
      playerAudioCtx.close().catch(() => {})
      playerAudioCtx = null
    }
  })

  return {
    isPlaying,
    playEnergy,
    playBands,
    progressRatio,
    durationSec,
    currentTimeSec,
    setSentenceText,
    seekTo,
    playSentence,
    stop,
  }
}

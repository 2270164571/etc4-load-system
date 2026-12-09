import { onBeforeUnmount, ref } from 'vue'
import { speaklabApi } from '../../../../api/modules/speaklab'
import type { SentenceScoreReport } from '../types'
import { createSilentBands, sampleAnalyserAudio } from '../utils/audioMetrics'
import { evaluateSpeechLocally } from '../utils/speechUtils'

interface SpeechRecognitionLike {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onerror: (() => void) | null
  start: () => void
  stop: () => void
}

export function useAudioRecorder() {
  const isRecording = ref(false)
  const micEnergy = ref(0)
  const micBands = ref<number[]>(createSilentBands())
  const micError = ref<string | null>(null)
  const noSoundWarning = ref(false)
  const recordingElapsedSec = ref(0)
  const pendingAudioUrl = ref<string | null>(null)
  const pendingTempAudioId = ref<string | null>(null)
  const pendingSaveSentenceIndex = ref<number | null>(null)

  let mediaStream: MediaStream | null = null
  let mediaRecorder: MediaRecorder | null = null
  let audioCtx: AudioContext | null = null
  let analyser: AnalyserNode | null = null
  let rafId: number | null = null
  let elapsedTimer: ReturnType<typeof setInterval> | null = null
  let chunks: Blob[] = []
  let rmsSamples: number[] = []
  let pauseFrames = 0
  let pauseCount = 0
  let inSilence = false
  let silentStreakMs = 0
  let startTime = 0
  const sessionAudioUrls: string[] = []
  let recognizedText = ''
  let recognition: SpeechRecognitionLike | null = null

  function clearPendingAudio() {
    if (pendingTempAudioId.value) {
      speaklabApi.discardTempAudio(pendingTempAudioId.value)
    }
    if (pendingAudioUrl.value && pendingAudioUrl.value.startsWith('blob:')) {
      URL.revokeObjectURL(pendingAudioUrl.value)
    }
    pendingTempAudioId.value = null
    pendingAudioUrl.value = null
    pendingSaveSentenceIndex.value = null
  }

  function cleanupHardware() {
    if (rafId !== null) {
      cancelAnimationFrame(rafId)
      rafId = null
    }
    if (elapsedTimer !== null) {
      clearInterval(elapsedTimer)
      elapsedTimer = null
    }
    if (recognition) {
      try {
        recognition.stop()
      } catch {
        // ignore
      }
      recognition = null
    }
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => t.stop())
      mediaStream = null
    }
    if (audioCtx) {
      audioCtx.close().catch(() => {})
      audioCtx = null
    }
    analyser = null
    micEnergy.value = 0
    micBands.value = createSilentBands()
    noSoundWarning.value = false
    recordingElapsedSec.value = 0
  }

  async function startRecording() {
    clearPendingAudio()
    micError.value = null
    noSoundWarning.value = false
    chunks = []
    rmsSamples = []
    pauseFrames = 0
    pauseCount = 0
    inSilence = false
    silentStreakMs = 0
    recognizedText = ''
    recordingElapsedSec.value = 0
    startTime = performance.now()
    elapsedTimer = globalThis.setInterval(() => {
      if (isRecording.value) {
        recordingElapsedSec.value = Math.max(0, (performance.now() - startTime) / 1000)
      }
    }, 200)

    if (!navigator.mediaDevices?.getUserMedia) {
      micError.value = '当前浏览器不支持麦克风采集'
      return false
    }

    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch {
      micError.value = '未获取到麦克风权限，请在浏览器地址栏允许访问麦克风'
      return false
    }

    try {
      audioCtx = new AudioContext()
      const source = audioCtx.createMediaStreamSource(mediaStream)
      analyser = audioCtx.createAnalyser()
      analyser.fftSize = 256
      source.connect(analyser)

      const buffer = new Uint8Array(analyser.frequencyBinCount)
      const freqBuffer = new Uint8Array(analyser.frequencyBinCount)
      let lastTick = performance.now()

      const sampleLoop = (now: number) => {
        if (!isRecording.value || !analyser) return
        const dt = now - lastTick
        lastTick = now
        const { rms, energy, bands } = sampleAnalyserAudio(analyser, freqBuffer, buffer, 4.5)
        rmsSamples.push(rms)
        micEnergy.value = energy
        micBands.value = bands

        if (rms < 0.015) {
          silentStreakMs += dt
          pauseFrames++
          if (pauseFrames > 22 && !inSilence) {
            inSilence = true
            pauseCount++
          }
          if (silentStreakMs > 2200) {
            noSoundWarning.value = true
          }
        } else {
          silentStreakMs = 0
          pauseFrames = 0
          inSilence = false
          noSoundWarning.value = false
        }
        rafId = requestAnimationFrame(sampleLoop)
      }

      isRecording.value = true
      rafId = requestAnimationFrame(sampleLoop)
    } catch {
      isRecording.value = true
    }

    if (typeof MediaRecorder !== 'undefined') {
      mediaRecorder = new MediaRecorder(mediaStream)
      mediaRecorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunks.push(ev.data)
      }
      mediaRecorder.start()
    }

    const SR = (window as unknown as Record<string, new () => SpeechRecognitionLike>).SpeechRecognition ||
      (window as unknown as Record<string, new () => SpeechRecognitionLike>).webkitSpeechRecognition
    if (SR) {
      try {
        recognition = new SR()
        recognition.lang = 'en-US'
        recognition.continuous = true
        recognition.interimResults = false
        recognition.onresult = (ev) => {
          const parts: string[] = []
          for (let i = 0; i < ev.results.length; i++) {
            parts.push(ev.results[i][0]?.transcript ?? '')
          }
          recognizedText = parts.join(' ').trim()
        }
        recognition.onerror = () => {}
        recognition.start()
      } catch {
        recognition = null
      }
    }

    return true
  }

  function stopAndEvaluate(
    speechId: string,
    sentenceId: string,
    referenceEn: string,
    sentenceIndex: number,
  ): Promise<{ report: SentenceScoreReport; audioUrl?: string }> {
    return new Promise((resolve) => {
      const durationSec = Math.max(0.5, (performance.now() - startTime) / 1000)
      const avgRms = rmsSamples.length
        ? rmsSamples.reduce((a, b) => a + b, 0) / rmsSamples.length
        : 0

      isRecording.value = false

      const finalize = async () => {
        const blob = chunks.length > 0 ? new Blob(chunks, { type: chunks[0].type || 'audio/webm' }) : new Blob([], { type: 'audio/webm' })
        const transcript = recognizedText || ''
        let sessionUrl: string | undefined
        if (blob.size > 0) {
          sessionUrl = URL.createObjectURL(blob)
          sessionAudioUrls.push(sessionUrl)
        }
        cleanupHardware()

        try {
          const res = await speaklabApi.evaluateRecording(speechId, sentenceId, blob, {
            transcript,
            durationSec,
            avgRms,
            pauseCount,
          })
          pendingTempAudioId.value = res.tempAudioId
          pendingAudioUrl.value = res.tempAudioUrl
          pendingSaveSentenceIndex.value = sentenceIndex
          resolve({ report: res.report, audioUrl: sessionUrl || res.tempAudioUrl })
          return
        } catch {
          // Offline/local fallback
          if (sessionUrl) {
            pendingAudioUrl.value = sessionUrl
            pendingSaveSentenceIndex.value = sentenceIndex
          }
          const report = evaluateSpeechLocally(referenceEn, transcript, avgRms, pauseCount, durationSec)
          resolve({ report, audioUrl: sessionUrl })
        }
      }

      if (mediaRecorder && mediaRecorder.state !== 'inactive') {
        mediaRecorder.onstop = () => {
          void finalize()
        }
        mediaRecorder.stop()
      } else {
        void finalize()
      }
    })
  }

  async function confirmPendingAudio(
    speechId: string,
    sentenceId: string,
    report?: SentenceScoreReport,
  ): Promise<string | null> {
    const tempId = pendingTempAudioId.value
    const localUrl = pendingAudioUrl.value
    if (tempId) {
      try {
        const savedUrl = await speaklabApi.confirmRecording(speechId, sentenceId, tempId, report)
        pendingTempAudioId.value = null
        pendingAudioUrl.value = null
        pendingSaveSentenceIndex.value = null
        return savedUrl
      } catch {
        // fallback below
      }
    }
    pendingTempAudioId.value = null
    pendingAudioUrl.value = null
    pendingSaveSentenceIndex.value = null
    return localUrl
  }

  onBeforeUnmount(() => {
    cleanupHardware()
    clearPendingAudio()
    sessionAudioUrls.forEach((url) => URL.revokeObjectURL(url))
    sessionAudioUrls.length = 0
  })

  function cancelRecording() {
    isRecording.value = false
    if (mediaRecorder) {
      mediaRecorder.ondataavailable = null
      mediaRecorder.onstop = null
      if (mediaRecorder.state !== 'inactive') {
        try {
          mediaRecorder.stop()
        } catch {
          // ignore
        }
      }
      mediaRecorder = null
    }
    chunks = []
    rmsSamples = []
    recognizedText = ''
    cleanupHardware()
  }

  return {
    isRecording,
    micEnergy,
    micBands,
    micError,
    noSoundWarning,
    recordingElapsedSec,
    pendingAudioUrl,
    pendingSaveSentenceIndex,
    startRecording,
    cancelRecording,
    stopAndEvaluate,
    confirmPendingAudio,
    clearPendingAudio,
  }
}

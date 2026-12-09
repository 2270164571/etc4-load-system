export type RepeatCount = 1 | 2 | 3 | 'infinite'
export type PlayMode = 'single' | 'continuous'
export type WaveState = 'idle' | 'playing' | 'recording' | 'scored'

export interface WordDiffItem {
  index: number
  text: string
  normalized: string
  status: 'ok' | 'missed' | 'misread'
}

export interface SentenceScoreReport {
  total: number
  accuracy: number
  fluency: number
  volume: number
  transcript: string
  advice: string
  wordDiffs: WordDiffItem[]
  timestamp: number
}

export interface AttemptHistoryItem {
  id: string
  report: SentenceScoreReport
  audioUrl?: string
  isSavedAudio?: boolean
  isDraft?: boolean
}

export interface PendingDraftRecord {
  id: string
  speechId: string
  sentenceId: string
  sentenceIndex: number
  report: SentenceScoreReport
  audioUrl?: string
}

export interface SpeechSentence {
  id: string
  en: string
  zh: string
  paragraphIdx?: number | null
  isKey?: boolean
  bestScore: number | null
  attempts: number
  hasSavedAudio: boolean
  savedAudioUrl?: string
  hasTtsAudio?: boolean
  ttsSizeBytes?: number | null
  ttsDurationSec?: number | null
  lastReport?: SentenceScoreReport
  history?: AttemptHistoryItem[]
}

export interface SpeechDocument {
  id: string
  title: string
  createdAt: number
  updatedAt: number
  sentences: SpeechSentence[]
}

export interface WordDefinitionItem {
  pos: string
  meaning: string
  isContextual?: boolean
}

export interface WordLookupResult {
  word: string
  lemma: string
  ipa: string
  definitions: WordDefinitionItem[]
  source?: string
  hasAudio?: boolean
  audioSizeBytes?: number | null
  audioDurationSec?: number | null
  audioUrl?: string
}

export interface ArcSlotLayout {
  offset: number
  y: number
  x: number
  width: number
  enSize: number
  zhSize: number
  opacity: number
}

export type ControlsDensity = 'spacious' | 'regular' | 'dense'

export interface OrbitGeometry {
  width: number
  height: number
  isCompact: boolean
  isNarrow: boolean
  sidebarWidth: number
  cx: number
  cy: number
  outerRadius: number
  innerRadius: number
  zoneBLeft: number
  zoneBWidth: number
  controlsLeft: number
  controlsWidth: number
  controlsScale: number
  controlsCenterX: number
  controlsDensity: ControlsDensity
  controlsTargetHeight: number
  waveformLeft: number
  waveformWidth: number
  waveformTop: number
  waveformHeight: number
  capsuleLeft: number
  capsuleWidth: number
  capsuleFontSize: number
  progressCardLeft: number
  progressCardWidth: number
  lowerTop: number
  arcSlots: ArcSlotLayout[]
}

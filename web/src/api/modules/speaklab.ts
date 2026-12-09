import { apiUrl, requestBlob, requestJson } from '../client'
import type { SentenceScoreReport, SpeechDocument, SpeechSentence, WordLookupResult } from '../../views/local/speaklab/types'

interface RawSentence {
  id: string
  en: string
  zh: string
  paragraph_idx?: number | null
  is_key?: boolean
  best_score: number | null
  attempts: number
  has_saved_audio: boolean
  saved_audio_url?: string
  has_tts_audio?: boolean
  tts_size_bytes?: number | null
  tts_duration_sec?: number | null
  last_report?: {
    total: number
    accuracy: number
    fluency: number
    volume: number
    transcript: string
    advice: string
    word_diffs: Array<{ index: number; text: string; normalized: string; status: 'ok' | 'missed' | 'misread' }>
    timestamp: number
  }
}

interface RawSpeech {
  id: string
  title: string
  created_at: number
  updated_at: number
  sentences: RawSentence[]
}

function mapSentence(raw: RawSentence): SpeechSentence {
  return {
    id: raw.id,
    en: raw.en,
    zh: raw.zh || '',
    paragraphIdx: raw.paragraph_idx ?? null,
    isKey: Boolean(raw.is_key),
    bestScore: raw.best_score,
    attempts: raw.attempts ?? 0,
    hasSavedAudio: Boolean(raw.has_saved_audio),
    savedAudioUrl: raw.saved_audio_url,
    hasTtsAudio: Boolean(raw.has_tts_audio),
    ttsSizeBytes: raw.tts_size_bytes ?? null,
    ttsDurationSec: raw.tts_duration_sec ?? null,
    lastReport: raw.last_report
      ? {
          total: raw.last_report.total,
          accuracy: raw.last_report.accuracy,
          fluency: raw.last_report.fluency,
          volume: raw.last_report.volume,
          transcript: raw.last_report.transcript,
          advice: raw.last_report.advice,
          wordDiffs: raw.last_report.word_diffs,
          timestamp: raw.last_report.timestamp,
        }
      : undefined,
  }
}

function mapSpeech(raw: RawSpeech): SpeechDocument {
  return {
    id: raw.id,
    title: raw.title,
    createdAt: raw.created_at,
    updatedAt: raw.updated_at,
    sentences: (raw.sentences ?? []).map(mapSentence),
  }
}

export type TtsGenerationMode = 'windows_sapi' | 'local' | 'remote_api'
export type AsrRunMode = 'local' | 'remote_api'

export interface LocalModelPreset {
  id: string
  name: string
  builtin?: boolean
  model: string
  base_url: string
  launch_mode: 'builtin' | 'custom'
  python_path: string
  model_path: string
  custom_command: string
  device: string
  dtype: 'bfloat16' | 'float16' | 'float32' | 'auto'
}

export interface SpeakLabTtsConfig {
  provider: 'http_compatible' | 'disabled'
  word_mode?: TtsGenerationMode
  sentence_mode?: TtsGenerationMode
  windows_voice?: string
  active_local_model_id?: string
  local_models?: LocalModelPreset[]
  model: string
  base_url: string
  voice: string
  speed?: number
  device: string
  dtype: 'bfloat16' | 'float16' | 'float32' | 'auto'
  timeout: number
  has_key: boolean
  launch_mode: 'builtin' | 'custom'
  python_path: string
  model_path: string
  custom_command: string
}

export interface SpeakLabAsrConfig {
  provider: 'http_compatible' | 'disabled'
  mode?: AsrRunMode
  active_local_model_id?: string
  local_models?: LocalModelPreset[]
  model: string
  base_url: string
  device: string
  dtype: 'bfloat16' | 'float16' | 'float32' | 'auto'
  timeout: number
  has_key: boolean
  launch_mode: 'builtin' | 'custom'
  python_path: string
  model_path: string
  custom_command: string
}

export interface SpeakLabModelsConfig {
  tts: SpeakLabTtsConfig
  asr: SpeakLabAsrConfig
  llm_advice_enabled: boolean
}

export interface SpeakLabModelTestSide {
  ok: boolean
  provider: string
  model?: string
  latency_ms?: number
  detail?: string
}

export interface SpeakLabModelsTestResult {
  tts: SpeakLabModelTestSide
  asr: SpeakLabModelTestSide
}

export type LocalModelState = 'running' | 'starting' | 'stopped' | 'error' | 'disabled'

export interface SpeakLabModelRuntimeStatus {
  target: 'tts' | 'asr'
  provider: 'http_compatible' | 'disabled'
  model: string
  base_url: string
  is_local: boolean
  port: number | null
  state: LocalModelState
  managed: boolean
  external: boolean
  pid: number | null
  exit_code: number | null
  started_at: number | null
  command_preview: string
  health: SpeakLabModelTestSide
  log_path: string
  log_tail: string
  error: string
  already_running?: boolean
}

export interface SpeakLabModelsStatus {
  tts: SpeakLabModelRuntimeStatus
  asr: SpeakLabModelRuntimeStatus
}

async function jsonRequest<T>(url: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { ...(init?.headers as Record<string, string> | undefined) }
  if (typeof init?.body === 'string' && !('Content-Type' in headers) && !('content-type' in headers)) {
    headers['Content-Type'] = 'application/json'
  }
  return requestJson<T>(url, {
    method: init?.method,
    body: init?.body,
    headers,
    signal: init?.signal ?? undefined,
  })
}

export const speaklabApi = {
  async listSpeeches(): Promise<Array<{ id: string; title: string }>> {
    const data = await jsonRequest<{ items: Array<{ id: string; title: string }> }>('/api/speaklab/speeches')
    return data.items
  },

  async getSpeech(speechId: string): Promise<SpeechDocument> {
    const raw = await jsonRequest<RawSpeech>(`/api/speaklab/speeches/${encodeURIComponent(speechId)}`)
    return mapSpeech(raw)
  },

  async importSpeech(title: string, text: string): Promise<SpeechDocument> {
    const raw = await jsonRequest<RawSpeech>(`/api/speaklab/speeches/import`, {
      method: 'POST',
      body: JSON.stringify({ title, text }),
    })
    return mapSpeech(raw)
  },

  async reorderSpeeches(speechIds: string[]): Promise<Array<{ id: string; title: string }>> {
    const data = await jsonRequest<{ items: Array<{ id: string; title: string }> }>(
      '/api/speaklab/speeches/reorder',
      {
        method: 'PUT',
        body: JSON.stringify({ speech_ids: speechIds }),
      },
    )
    return data.items
  },

  async previewSplit(text: string): Promise<Array<{ en: string; zh: string }>> {
    const data = await jsonRequest<{ sentences: Array<{ en: string; zh: string }> }>(
      '/api/speaklab/speeches/preview-split',
      {
        method: 'POST',
        body: JSON.stringify({ text }),
      },
    )
    return data.sentences
  },

  async replaceSpeechSentences(speechId: string, title: string, text: string): Promise<SpeechDocument> {
    const raw = await jsonRequest<RawSpeech>(
      `/api/speaklab/speeches/${encodeURIComponent(speechId)}/replace-sentences`,
      {
        method: 'PUT',
        body: JSON.stringify({ title, text }),
      },
    )
    return mapSpeech(raw)
  },

  async deleteSpeech(speechId: string): Promise<void> {
    await jsonRequest<{ deleted: boolean }>(`/api/speaklab/speeches/${encodeURIComponent(speechId)}`, {
      method: 'DELETE',
    })
  },

  async updateSentence(speechId: string, sentenceId: string, en: string, zh: string): Promise<SpeechDocument> {
    const raw = await jsonRequest<RawSpeech>(
      `/api/speaklab/speeches/${encodeURIComponent(speechId)}/sentences/${encodeURIComponent(sentenceId)}`,
      { method: 'PUT', body: JSON.stringify({ en, zh }) },
    )
    return mapSpeech(raw)
  },

  async mergeNext(speechId: string, sentenceId: string): Promise<SpeechDocument> {
    const raw = await jsonRequest<RawSpeech>(
      `/api/speaklab/speeches/${encodeURIComponent(speechId)}/sentences/${encodeURIComponent(sentenceId)}/merge-next`,
      { method: 'POST' },
    )
    return mapSpeech(raw)
  },

  async splitSentence(speechId: string, sentenceId: string, charPos: number): Promise<SpeechDocument> {
    const raw = await jsonRequest<RawSpeech>(
      `/api/speaklab/speeches/${encodeURIComponent(speechId)}/sentences/${encodeURIComponent(sentenceId)}/split`,
      { method: 'POST', body: JSON.stringify({ char_pos: charPos }) },
    )
    return mapSpeech(raw)
  },

  async deleteSentence(speechId: string, sentenceId: string): Promise<SpeechDocument> {
    const raw = await jsonRequest<RawSpeech>(
      `/api/speaklab/speeches/${encodeURIComponent(speechId)}/sentences/${encodeURIComponent(sentenceId)}`,
      { method: 'DELETE' },
    )
    return mapSpeech(raw)
  },

  sentenceTtsUrl(speechId: string, sentenceId: string, cacheBust = false): string {
    const base = `/api/speaklab/speeches/${encodeURIComponent(speechId)}/sentences/${encodeURIComponent(sentenceId)}/tts`
    return cacheBust ? `${base}?t=${Date.now()}` : base
  },

  async generateSentenceTts(
    speechId: string,
    sentenceId: string,
    force = false,
  ): Promise<{ ready: boolean; audioUrl: string; sizeBytes: number | null; durationSec: number | null }> {
    const suffix = force ? '?force=true' : ''
    const data = await jsonRequest<{
      ready: boolean
      audio_url: string
      size_bytes?: number | null
      duration_sec?: number | null
    }>(
      `/api/speaklab/speeches/${encodeURIComponent(speechId)}/sentences/${encodeURIComponent(sentenceId)}/tts/generate${suffix}`,
      { method: 'POST' },
    )
    return {
      ready: data.ready,
      audioUrl: data.audio_url,
      sizeBytes: data.size_bytes ?? null,
      durationSec: data.duration_sec ?? null,
    }
  },

  async retranslateSentence(
    speechId: string,
    sentenceId: string,
  ): Promise<{ doc: SpeechDocument; zh: string; source: string; message: string }> {
    const data = await jsonRequest<{
      doc: RawSpeech
      zh: string
      source: string
      message: string
    }>(
      `/api/speaklab/speeches/${encodeURIComponent(speechId)}/sentences/${encodeURIComponent(sentenceId)}/retranslate`,
      { method: 'POST' },
    )
    return {
      doc: mapSpeech(data.doc),
      zh: data.zh,
      source: data.source,
      message: data.message,
    }
  },

  async retranslateSpeech(
    speechId: string,
    mode: 'missing' | 'all' = 'all',
  ): Promise<{ doc: SpeechDocument; translatedCount: number; source: string; message: string }> {
    const data = await jsonRequest<{
      doc: RawSpeech
      translated_count: number
      source: string
      message: string
    }>(`/api/speaklab/speeches/${encodeURIComponent(speechId)}/retranslate`, {
      method: 'POST',
      body: JSON.stringify({ mode }),
    })
    return {
      doc: mapSpeech(data.doc),
      translatedCount: data.translated_count,
      source: data.source,
      message: data.message,
    }
  },

  async toggleKeySentence(speechId: string, sentenceId: string): Promise<SpeechDocument> {
    const raw = await jsonRequest<RawSpeech>(
      `/api/speaklab/speeches/${encodeURIComponent(speechId)}/sentences/${encodeURIComponent(sentenceId)}/toggle-key`,
      { method: 'POST' },
    )
    return mapSpeech(raw)
  },

  async generateSpeechTtsBatch(
    speechId: string,
    mode: 'missing' | 'all' = 'missing',
  ): Promise<{ doc: SpeechDocument; readyCount: number; skippedCount: number; fallbackCount: number; chunkCount: number }> {
    const data = await jsonRequest<{
      doc: RawSpeech
      ready_count: number
      skipped_count: number
      fallback_count: number
      chunk_count: number
    }>(`/api/speaklab/speeches/${encodeURIComponent(speechId)}/tts/generate-batch`, {
      method: 'POST',
      body: JSON.stringify({ mode }),
    })
    return {
      doc: mapSpeech(data.doc),
      readyCount: data.ready_count,
      skippedCount: data.skipped_count,
      fallbackCount: data.fallback_count,
      chunkCount: data.chunk_count,
    }
  },

  async getSpeechTtsBatchProgress(
    speechId: string,
  ): Promise<{ active: boolean; pct: number; doneChunks: number; totalChunks: number }> {
    const data = await jsonRequest<{
      active: boolean
      pct: number
      done_chunks: number
      total_chunks: number
    }>(`/api/speaklab/speeches/${encodeURIComponent(speechId)}/tts/batch/progress`)
    return {
      active: Boolean(data.active),
      pct: Number(data.pct || 0),
      doneChunks: Number(data.done_chunks || 0),
      totalChunks: Number(data.total_chunks || 0),
    }
  },

  async lookupWord(word: string, contextSentence: string, force = false, speechId = ''): Promise<WordLookupResult> {
    const raw = await jsonRequest<{
      word: string
      lemma: string
      ipa: string
      definitions: Array<{ pos: string; meaning: string; is_contextual?: boolean }>
      source?: string
      has_audio?: boolean
      audio_size_bytes?: number | null
      audio_duration_sec?: number | null
      audio_url?: string
    }>('/api/speaklab/words/lookup', {
      method: 'POST',
      body: JSON.stringify({ word, context_sentence: contextSentence, force, speech_id: speechId }),
    })
    return {
      word: raw.word,
      lemma: raw.lemma,
      ipa: raw.ipa,
      definitions: raw.definitions.map((d) => ({
        pos: d.pos,
        meaning: d.meaning,
        isContextual: d.is_contextual,
      })),
      source: raw.source,
      hasAudio: Boolean(raw.has_audio),
      audioSizeBytes: raw.audio_size_bytes ?? null,
      audioDurationSec: raw.audio_duration_sec ?? null,
      audioUrl: raw.audio_url,
    }
  },

  async getSpeechWordsCache(speechId: string): Promise<Record<string, WordLookupResult>> {
    const data = await jsonRequest<{
      speech_id: string
      items: Record<
        string,
        {
          word: string
          lemma: string
          ipa: string
          definitions: Array<{ pos: string; meaning: string; is_contextual?: boolean }>
          source?: string
          has_audio?: boolean
          audio_size_bytes?: number | null
          audio_duration_sec?: number | null
          audio_url?: string
        }
      >
    }>(`/api/speaklab/speeches/${encodeURIComponent(speechId)}/words/cache`)
    const out: Record<string, WordLookupResult> = {}
    for (const [key, raw] of Object.entries(data.items || {})) {
      out[key] = {
        word: raw.word,
        lemma: raw.lemma,
        ipa: raw.ipa,
        definitions: (raw.definitions || []).map((d) => ({
          pos: d.pos,
          meaning: d.meaning,
          isContextual: Boolean(d.is_contextual),
        })),
        hasAudio: Boolean(raw.has_audio),
        audioSizeBytes: raw.audio_size_bytes ?? null,
        audioDurationSec: raw.audio_duration_sec ?? null,
        audioUrl: raw.audio_url ?? '',
        source: raw.source,
      }
    }
    return out
  },

  async getWordsAudioStatus(words: string[]): Promise<
    Record<
      string,
      {
        hasAudio: boolean
        audioSizeBytes: number | null
        audioDurationSec: number | null
        audioUrl: string
      }
    >
  > {
    if (!words.length) return {}
    const data = await jsonRequest<{
      items: Record<
        string,
        {
          has_audio?: boolean
          audio_size_bytes?: number | null
          audio_duration_sec?: number | null
          audio_url?: string
        }
      >
    }>('/api/speaklab/words/audio-status', {
      method: 'POST',
      body: JSON.stringify({ words }),
    })
    const out: Record<
      string,
      {
        hasAudio: boolean
        audioSizeBytes: number | null
        audioDurationSec: number | null
        audioUrl: string
      }
    > = {}
    for (const [key, raw] of Object.entries(data.items || {})) {
      out[key] = {
        hasAudio: Boolean(raw.has_audio),
        audioSizeBytes: raw.audio_size_bytes ?? null,
        audioDurationSec: raw.audio_duration_sec ?? null,
        audioUrl: raw.audio_url ?? '',
      }
    }
    return out
  },

  wordAudioUrl(word: string, cacheBust = false): string {
    const base = `/api/speaklab/words/audio/${encodeURIComponent(word)}`
    return cacheBust ? `${base}?t=${Date.now()}` : base
  },

  async generateWordAudio(
    word: string,
    force = false,
  ): Promise<{ ready: boolean; word: string; lemma: string; audioUrl: string; sizeBytes: number | null; durationSec: number | null }> {
    const suffix = force ? '?force=true' : ''
    const data = await jsonRequest<{
      ready: boolean
      word?: string
      lemma: string
      audio_url: string
      size_bytes?: number | null
      duration_sec?: number | null
    }>(`/api/speaklab/words/audio/${encodeURIComponent(word)}/generate${suffix}`, { method: 'POST' })
    return {
      ready: data.ready,
      word: data.word || word,
      lemma: data.lemma,
      audioUrl: data.audio_url,
      sizeBytes: data.size_bytes ?? null,
      durationSec: data.duration_sec ?? null,
    }
  },

  async evaluateRecording(
    speechId: string,
    sentenceId: string,
    audioBlob: Blob,
    meta: {
      transcript: string
      durationSec: number
      avgRms: number
      pauseCount: number
    },
  ): Promise<{
    report: SentenceScoreReport
    tempAudioId: string
    tempAudioUrl: string
  }> {
    const params = new URLSearchParams({
      filename: audioBlob.type.includes('wav') ? 'recording.wav' : 'recording.webm',
      client_transcript: meta.transcript,
      client_duration_sec: String(meta.durationSec),
      client_avg_rms: String(meta.avgRms),
      client_pause_count: String(meta.pauseCount),
    })
    const data = await requestJson<{
      report: NonNullable<RawSentence['last_report']>
      temp_audio_id: string
      temp_audio_url: string
    }>(
      `/api/speaklab/speeches/${encodeURIComponent(speechId)}/sentences/${encodeURIComponent(sentenceId)}/evaluate?${params}`,
      {
        method: 'POST',
        headers: { 'Content-Type': audioBlob.type || 'audio/webm' },
        body: audioBlob,
      },
    )
    return {
      report: {
        total: data.report.total,
        accuracy: data.report.accuracy,
        fluency: data.report.fluency,
        volume: data.report.volume,
        transcript: data.report.transcript,
        advice: data.report.advice,
        wordDiffs: data.report.word_diffs,
        timestamp: data.report.timestamp,
      },
      tempAudioId: data.temp_audio_id,
      tempAudioUrl: data.temp_audio_url,
    }
  },

  async confirmRecording(
    speechId: string,
    sentenceId: string,
    tempAudioId: string,
    report?: SentenceScoreReport,
  ): Promise<string> {
    const data = await jsonRequest<{ saved: boolean; saved_audio_url: string }>(
      `/api/speaklab/speeches/${encodeURIComponent(speechId)}/sentences/${encodeURIComponent(sentenceId)}/recordings/confirm`,
      {
        method: 'POST',
        body: JSON.stringify({
          temp_audio_id: tempAudioId,
          ...(report ? { report } : {}),
        }),
      },
    )
    return data.saved_audio_url
  },

  async discardTempAudio(tempAudioId: string): Promise<void> {
    await requestJson(`/api/speaklab/temp-audio/${encodeURIComponent(tempAudioId)}`, { method: 'DELETE' }).catch(() => {})
  },

  async getModelsConfig(): Promise<SpeakLabModelsConfig> {
    return jsonRequest<SpeakLabModelsConfig>('/api/speaklab/models/config')
  },

  async saveModelsConfig(payload: {
    tts?: Partial<SpeakLabTtsConfig> & { api_key?: string; clear_key?: boolean }
    asr?: Partial<SpeakLabAsrConfig> & { api_key?: string; clear_key?: boolean }
    llm_advice_enabled?: boolean
  }): Promise<SpeakLabModelsConfig> {
    return jsonRequest<SpeakLabModelsConfig>('/api/speaklab/models/config', {
      method: 'PUT',
      body: JSON.stringify(payload),
    })
  },

  async testModels(): Promise<SpeakLabModelsTestResult> {
    return jsonRequest<SpeakLabModelsTestResult>('/api/speaklab/models/test', {
      method: 'POST',
      body: JSON.stringify({}),
    })
  },

  async testWindowsTts(): Promise<{
    ok: boolean
    voice?: string
    voices?: Array<{ name: string; culture: string; gender: string }>
    bytes?: number
    latency_ms?: number
    detail?: string
  }> {
    return jsonRequest<{
      ok: boolean
      voice?: string
      voices?: Array<{ name: string; culture: string; gender: string }>
      bytes?: number
      latency_ms?: number
      detail?: string
    }>(
      '/api/speaklab/models/tts/test-windows',
      {
        method: 'POST',
        body: JSON.stringify({}),
      },
    )
  },

  async listWindowsVoices(): Promise<Array<{ name: string; culture: string; gender: string }>> {
    const data = await jsonRequest<{ voices: Array<{ name: string; culture: string; gender: string }> }>(
      '/api/speaklab/models/tts/windows-voices',
    )
    return data.voices || []
  },

  windowsVoiceSampleUrl(voice: string): string {
    return apiUrl(`/api/speaklab/models/tts/windows-sample?voice=${encodeURIComponent(voice || '')}`)
  },

  ttsVoiceSampleUrl(voice: string): string {
    return apiUrl(`/api/speaklab/models/tts/sample/${encodeURIComponent(voice || 'default')}`)
  },

  async previewTtsVoice(voice: string, text?: string): Promise<Blob> {
    return requestBlob('/api/speaklab/models/tts/preview', {
      method: 'POST',
      body: { voice, text: text ?? '' },
      fallbackError: '试听失败',
    })
  },

  async getModelsStatus(): Promise<SpeakLabModelsStatus> {
    return jsonRequest<SpeakLabModelsStatus>('/api/speaklab/models/status')
  },

  async startLocalModel(target: 'tts' | 'asr'): Promise<SpeakLabModelRuntimeStatus> {
    return jsonRequest<SpeakLabModelRuntimeStatus>(`/api/speaklab/models/${target}/start`, {
      method: 'POST',
      body: JSON.stringify({}),
    })
  },

  async stopLocalModel(target: 'tts' | 'asr'): Promise<{ target: string; stopped: boolean; status: SpeakLabModelRuntimeStatus }> {
    return jsonRequest<{ target: string; stopped: boolean; status: SpeakLabModelRuntimeStatus }>(
      `/api/speaklab/models/${target}/stop`,
      {
        method: 'POST',
        body: JSON.stringify({}),
      },
    )
  },
}

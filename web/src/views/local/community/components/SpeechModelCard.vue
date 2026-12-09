<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { requestBlob } from '../../../../api/client'
import {
  speaklabApi,
  type AsrRunMode,
  type LocalModelPreset,
  type SpeakLabModelRuntimeStatus,
  type TtsGenerationMode,
} from '../../../../api/modules/speaklab'
import Icon from '../../../../components/Icon.vue'

export interface SpeechModelFormState {
  provider: 'http_compatible' | 'disabled'
  word_mode?: TtsGenerationMode
  sentence_mode?: TtsGenerationMode
  windows_voice?: string
  mode?: AsrRunMode
  active_local_model_id?: string
  local_models?: LocalModelPreset[]
  base_url: string
  model: string
  voice?: string
  speed?: number
  device: string
  dtype: 'bfloat16' | 'float16' | 'float32' | 'auto'
  timeout: number
  has_key: boolean
  api_key: string
  clear_key: boolean
  launch_mode: 'builtin' | 'custom'
  python_path: string
  model_path: string
  custom_command: string
}

const props = defineProps<{
  kind: 'tts' | 'asr'
  title: string
  description: string
  form: SpeechModelFormState
  runtimeStatus: SpeakLabModelRuntimeStatus | null
  busy: boolean
  actionBusy: boolean
  saveState?: 'idle' | 'saving' | 'saved' | 'error'
  saveMessage?: string
}>()

const emit = defineEmits<{
  autoSave: []
  test: []
  start: []
  stop: []
  refreshStatus: []
}>()

const logOpen = ref(false)
const activeTtsTarget = ref<'word' | 'sentence'>('word')
const windowsTesting = ref(false)
const windowsTestBanner = ref<{ tone: 'ok' | 'error'; text: string } | null>(null)
const windowsVoices = ref<Array<{ name: string; culture: string; gender: string }>>([])
const windowsVoicesLoading = ref(false)
const windowsPreviewBusy = ref(false)
const windowsPreviewPlaying = ref(false)
const windowsPreviewError = ref('')
const addingLocalModel = ref(false)

const newLocalDraft = reactive<{
  name: string
  base_url: string
  model: string
  launch_mode: 'builtin' | 'custom'
  python_path: string
  model_path: string
  custom_command: string
  device: string
  dtype: 'bfloat16' | 'float16' | 'float32' | 'auto'
}>({
  name: '',
  base_url: props.kind === 'tts' ? 'http://127.0.0.1:8781' : 'http://127.0.0.1:8783',
  model: '',
  launch_mode: 'builtin',
  python_path: '',
  model_path: '',
  custom_command: '',
  device: 'cuda:0',
  dtype: 'bfloat16',
})

watch(
  () => props.runtimeStatus?.state,
  (nextState, prevState) => {
    if (nextState === 'error' && prevState !== 'error') {
      logOpen.value = true
    }
  },
)

const shortTag = computed(() => (props.kind === 'tts' ? 'TTS' : 'STT'))

const TTS_MODE_OPTIONS: Array<{ value: TtsGenerationMode; label: string; short: string }> = [
  { value: 'windows_sapi', label: 'Windows 离线', short: 'Win离线' },
  { value: 'local', label: '本地大模型', short: '本地模型' },
  { value: 'remote_api', label: 'API 接口', short: 'API' },
]

const ASR_MODE_OPTIONS: Array<{ value: AsrRunMode; label: string; short: string }> = [
  { value: 'local', label: '本地大模型', short: '本地模型' },
  { value: 'remote_api', label: 'API 接口', short: 'API' },
]

const modeOptions = computed(() => (props.kind === 'tts' ? TTS_MODE_OPTIONS : ASR_MODE_OPTIONS))

const currentMode = computed<TtsGenerationMode | AsrRunMode>(() => {
  if (props.kind === 'tts') {
    const raw =
      activeTtsTarget.value === 'word'
        ? props.form.word_mode || 'windows_sapi'
        : props.form.sentence_mode || 'local'
    return (raw as string) === 'local_default' || (raw as string) === 'local_custom' ? 'local' : raw
  }
  const raw = props.form.mode || 'local'
  return (raw as string) === 'local_default' || (raw as string) === 'local_custom' ? 'local' : raw
})

const activeModeIndex = computed(() => {
  const idx = modeOptions.value.findIndex((o) => o.value === currentMode.value)
  return idx >= 0 ? idx : 0
})

const sliderThumbStyle = computed(() => {
  const count = modeOptions.value.length
  return {
    width: `calc((100% - 8px) / ${count})`,
    transform: `translateX(${activeModeIndex.value * 100}%)`,
  }
})

function modeLabelOf(mode?: string): string {
  if (mode === 'local_default' || mode === 'local_custom') return '本地模型'
  const found = TTS_MODE_OPTIONS.find((o) => o.value === mode)
  return found?.short ?? '本地模型'
}

const localModelsList = computed<LocalModelPreset[]>(() => {
  if (props.form.local_models?.length) return props.form.local_models
  return [
    props.kind === 'tts'
      ? {
          id: 'builtin-kokoro',
          name: 'Kokoro-82M（系统默认）',
          builtin: true,
          model: 'kokoro',
          base_url: 'http://127.0.0.1:8880',
          launch_mode: 'builtin',
          python_path: '',
          model_path: '',
          custom_command: '',
          device: 'cuda:0',
          dtype: 'bfloat16',
        }
      : {
          id: 'builtin-qwen3-asr',
          name: 'Qwen3-ASR-0.6B（系统默认）',
          builtin: true,
          model: 'Qwen3-ASR-0.6B',
          base_url: 'http://127.0.0.1:8782',
          launch_mode: 'builtin',
          python_path: '',
          model_path: '',
          custom_command: '',
          device: 'cuda:0',
          dtype: 'bfloat16',
        },
  ]
})

const activeLocalModel = computed<LocalModelPreset>(() => {
  const id = props.form.active_local_model_id
  return localModelsList.value.find((m) => m.id === id) ?? localModelsList.value[0]
})

const isLocalUrl = computed(() => {
  try {
    const u = new URL(props.form.base_url.trim())
    return ['127.0.0.1', 'localhost', '0.0.0.0', '::1', '[::1]'].includes(u.hostname)
  } catch {
    return false
  }
})

const stateMeta = computed(() => {
  const st = props.runtimeStatus
  if (!st || st.state === 'disabled') {
    return { label: '未启用', tone: 'neutral' }
  }
  if (st.state === 'running') {
    return { label: st.external ? '外部服务运行中' : '本地服务运行中', tone: 'green' }
  }
  if (st.state === 'starting') {
    return { label: '正在启动并加载模型…', tone: 'amber' }
  }
  if (st.state === 'error') {
    return { label: '启动失败', tone: 'red' }
  }
  return { label: '未启动', tone: 'neutral' }
})

const runtimeSourceText = computed(() => {
  const st = props.runtimeStatus
  if (!st || st.state === 'disabled') return '未连接'
  const parts: string[] = []
  if (st.pid) parts.push(`PID ${st.pid}`)
  if (st.health?.latency_ms !== null && st.health?.latency_ms !== undefined) parts.push(`${st.health.latency_ms} ms`)
  if (st.base_url) parts.push(st.base_url)
  return parts.join(' · ') || '本机待机'
})

const runtimeHint = computed(() => {
  const st = props.runtimeStatus
  if (!st) return ''
  if (st.error) return st.error
  if (st.state === 'starting') return '模型首次加载可能需要 15–60 秒，请耐心等待（可展开日志查看实时输出）。'
  if (st.state === 'running') return ''
  if (st.health?.detail) return st.health.detail
  return ''
})

function emitAutoSave() {
  emit('autoSave')
}

function applyPresetToForm(preset: LocalModelPreset) {
  props.form.active_local_model_id = preset.id
  props.form.model = preset.model
  props.form.base_url = preset.base_url
  props.form.launch_mode = preset.launch_mode
  props.form.python_path = preset.python_path
  props.form.model_path = preset.model_path
  props.form.custom_command = preset.custom_command
  props.form.device = preset.device
  props.form.dtype = preset.dtype
}

function selectLocalModel(modelId: string) {
  const target = localModelsList.value.find((m) => m.id === modelId)
  if (!target) return
  addingLocalModel.value = false
  applyPresetToForm(target)
  emitAutoSave()
}

function syncCustomModelEdits() {
  const current = activeLocalModel.value
  if (!current || current.builtin) {
    emitAutoSave()
    return
  }
  const list = localModelsList.value.map((m) =>
    m.id === current.id
      ? {
          ...m,
          model: props.form.model,
          base_url: props.form.base_url,
          launch_mode: props.form.launch_mode,
          python_path: props.form.python_path,
          model_path: props.form.model_path,
          custom_command: props.form.custom_command,
          device: props.form.device,
          dtype: props.form.dtype,
        }
      : m,
  )
  props.form.local_models = list
  emitAutoSave()
}

function openAddLocalModel() {
  addingLocalModel.value = true
  newLocalDraft.name = ''
  newLocalDraft.base_url = props.kind === 'tts' ? 'http://127.0.0.1:8781' : 'http://127.0.0.1:8783'
  newLocalDraft.model = props.kind === 'tts' ? 'Qwen3-TTS-1.7B' : 'Qwen3-ASR-1.7B'
  newLocalDraft.launch_mode = 'builtin'
  newLocalDraft.python_path = ''
  newLocalDraft.model_path = ''
  newLocalDraft.custom_command = ''
  newLocalDraft.device = 'cuda:0'
  newLocalDraft.dtype = 'bfloat16'
}

function confirmAddLocalModel() {
  const id = `custom-${Date.now().toString(36)}`
  const name = newLocalDraft.name.trim() || newLocalDraft.model.trim() || '自定义本地模型'
  const preset: LocalModelPreset = {
    id,
    name,
    builtin: false,
    model: newLocalDraft.model.trim() || name,
    base_url: newLocalDraft.base_url.trim() || (props.kind === 'tts' ? 'http://127.0.0.1:8781' : 'http://127.0.0.1:8783'),
    launch_mode: newLocalDraft.launch_mode,
    python_path: newLocalDraft.python_path.trim(),
    model_path: newLocalDraft.model_path.trim(),
    custom_command: newLocalDraft.custom_command.trim(),
    device: newLocalDraft.device.trim() || 'cuda:0',
    dtype: newLocalDraft.dtype,
  }
  props.form.local_models = [...localModelsList.value, preset]
  applyPresetToForm(preset)
  addingLocalModel.value = false
  emitAutoSave()
}

function deleteActiveCustomModel() {
  const current = activeLocalModel.value
  if (!current || current.builtin) return
  const nextList = localModelsList.value.filter((m) => m.id !== current.id)
  props.form.local_models = nextList
  if (nextList[0]) {
    applyPresetToForm(nextList[0])
  }
  emitAutoSave()
}

async function loadWindowsVoices() {
  if (props.kind !== 'tts' || windowsVoicesLoading.value) return
  windowsVoicesLoading.value = true
  try {
    const list = await speaklabApi.listWindowsVoices()
    if (list.length) {
      windowsVoices.value = list
      if (!props.form.windows_voice) {
        const en = list.find((v) => v.culture.toLowerCase().startsWith('en')) || list[0]
        if (en) props.form.windows_voice = en.name
      }
    }
  } catch {
    // ignore background voice list fetch failure
  } finally {
    windowsVoicesLoading.value = false
  }
}

async function selectMode(nextMode: TtsGenerationMode | AsrRunMode) {
  if (windowsTesting.value || nextMode === currentMode.value) return
  windowsTestBanner.value = null

  if (props.kind === 'tts' && nextMode === 'windows_sapi') {
    windowsTesting.value = true
    try {
      const res = await speaklabApi.testWindowsTts()
      if (!res.ok) {
        windowsTestBanner.value = {
          tone: 'error',
          text: res.detail || 'Windows 原生离线语音测试未通过，无法切换。',
        }
        return
      }
      if (res.voices?.length) {
        windowsVoices.value = res.voices
      }
      if (!props.form.windows_voice && res.voice) {
        props.form.windows_voice = res.voice
      }
      if (activeTtsTarget.value === 'word') {
        props.form.word_mode = 'windows_sapi'
      } else {
        props.form.sentence_mode = 'windows_sapi'
      }
      windowsTestBanner.value = {
        tone: 'ok',
        text: `测试通过（${res.voice || 'Windows SAPI5'} · ${res.latency_ms ?? '--'} ms），已自动切换并保存`,
      }
      emitAutoSave()
    } catch (err) {
      windowsTestBanner.value = {
        tone: 'error',
        text: err instanceof Error ? err.message : 'Windows 原生语音检测失败',
      }
    } finally {
      windowsTesting.value = false
    }
    return
  }

  props.form.provider = 'http_compatible'
  if (props.kind === 'tts') {
    if (activeTtsTarget.value === 'word') {
      props.form.word_mode = nextMode as TtsGenerationMode
    } else {
      props.form.sentence_mode = nextMode as TtsGenerationMode
    }
  } else {
    props.form.mode = nextMode as AsrRunMode
  }
  emitAutoSave()
}

async function retestWindowsSapi() {
  if (windowsTesting.value) return
  windowsTesting.value = true
  windowsTestBanner.value = null
  try {
    const res = await speaklabApi.testWindowsTts()
    if (res.voices?.length) {
      windowsVoices.value = res.voices
    }
    windowsTestBanner.value = res.ok
      ? { tone: 'ok', text: `测试通过（${res.voice || 'Windows SAPI5'} · ${res.latency_ms ?? '--'} ms）` }
      : { tone: 'error', text: res.detail || 'Windows 原生语音不可用' }
  } catch (err) {
    windowsTestBanner.value = {
      tone: 'error',
      text: err instanceof Error ? err.message : '检测失败',
    }
  } finally {
    windowsTesting.value = false
  }
}

async function handlePreviewWindowsVoice() {
  if (props.kind !== 'tts' || windowsPreviewBusy.value) return
  if (windowsPreviewPlaying.value) {
    stopPreviewAudio()
    windowsPreviewPlaying.value = false
    return
  }
  windowsPreviewError.value = ''
  windowsPreviewBusy.value = true
  try {
    const voice = (props.form.windows_voice || '').trim()
    const blob = await requestBlob(speaklabApi.windowsVoiceSampleUrl(voice), { fallbackError: '试听失败' })
    stopPreviewAudio()
    const audioSrc = URL.createObjectURL(blob)
    activeAudioUrl = audioSrc
    const audio = new Audio(audioSrc)
    activeAudio = audio
    audio.onended = () => {
      stopPreviewAudio()
      windowsPreviewPlaying.value = false
    }
    audio.onerror = () => {
      windowsPreviewError.value = '音频播放失败'
      stopPreviewAudio()
      windowsPreviewPlaying.value = false
    }
    windowsPreviewPlaying.value = true
    await audio.play()
  } catch (err) {
    windowsPreviewError.value = err instanceof Error ? err.message : 'Windows 音色试听失败'
    stopPreviewAudio()
    windowsPreviewPlaying.value = false
  } finally {
    windowsPreviewBusy.value = false
  }
}

onMounted(() => {
  if (props.kind === 'tts') {
    void loadWindowsVoices()
  }
})

const VOICE_PRESETS = [
  { value: 'bf_emma', label: 'Emma · 英式女声（默认）', accent: 'uk' },
  { value: 'bf_alice', label: 'Alice · 英式女声', accent: 'uk' },
  { value: 'bf_isabella', label: 'Isabella · 英式女声', accent: 'uk' },
  { value: 'bf_lily', label: 'Lily · 英式女声', accent: 'uk' },
  { value: 'bm_daniel', label: 'Daniel · 英式男声', accent: 'uk' },
  { value: 'bm_george', label: 'George · 英式男声', accent: 'uk' },
  { value: 'bm_fable', label: 'Fable · 英式男声', accent: 'uk' },
  { value: 'bm_lewis', label: 'Lewis · 英式男声', accent: 'uk' },
  { value: 'af_heart', label: 'Heart · 美式女声', accent: 'us' },
  { value: 'af_bella', label: 'Bella · 美式女声', accent: 'us' },
  { value: 'af_nicole', label: 'Nicole · 美式女声', accent: 'us' },
  { value: 'af_nova', label: 'Nova · 美式女声', accent: 'us' },
  { value: 'af_sarah', label: 'Sarah · 美式女声', accent: 'us' },
  { value: 'af_sky', label: 'Sky · 美式女声', accent: 'us' },
  { value: 'af_alloy', label: 'Alloy · 美式女声', accent: 'us' },
  { value: 'af_aoede', label: 'Aoede · 美式女声', accent: 'us' },
  { value: 'af_jessica', label: 'Jessica · 美式女声', accent: 'us' },
  { value: 'af_kore', label: 'Kore · 美式女声', accent: 'us' },
  { value: 'af_river', label: 'River · 美式女声', accent: 'us' },
  { value: 'am_adam', label: 'Adam · 美式男声', accent: 'us' },
  { value: 'am_echo', label: 'Echo · 美式男声', accent: 'us' },
  { value: 'am_eric', label: 'Eric · 美式男声', accent: 'us' },
  { value: 'am_fenrir', label: 'Fenrir · 美式男声', accent: 'us' },
  { value: 'am_liam', label: 'Liam · 美式男声', accent: 'us' },
  { value: 'am_michael', label: 'Michael · 美式男声', accent: 'us' },
  { value: 'am_onyx', label: 'Onyx · 美式男声', accent: 'us' },
  { value: 'am_puck', label: 'Puck · 美式男声', accent: 'us' },
] as const

const voiceAccent = ref<'uk' | 'us'>(
  (props.form.voice || '').startsWith('a') ? 'us' : 'uk',
)

watch(
  () => props.form.voice,
  (val) => {
    const v = (val || '').trim()
    if (v.startsWith('a')) voiceAccent.value = 'us'
    else if (v.startsWith('b')) voiceAccent.value = 'uk'
  },
)

const filteredVoices = computed(() =>
  VOICE_PRESETS.filter((v) => v.accent === voiceAccent.value),
)

watch(voiceAccent, (acc) => {
  const cur = (props.form.voice || '').trim()
  if (!filteredVoices.value.some((v) => v.value === cur)) {
    const first = VOICE_PRESETS.find((v) => v.accent === acc)
    if (first) {
      props.form.voice = first.value
      emitAutoSave()
    }
  }
})

const selectedVoicePreset = computed({
  get: () => {
    const val = (props.form.voice || 'bf_emma').trim()
    if (filteredVoices.value.some((v) => v.value === val)) return val
    return filteredVoices.value[0]?.value ?? 'bf_emma'
  },
  set: (next: string) => {
    props.form.voice = next
    emitAutoSave()
  },
})

const previewBusy = ref(false)
const previewPlaying = ref(false)
const previewError = ref('')
let activeAudio: HTMLAudioElement | null = null
let activeAudioUrl = ''

function stopPreviewAudio() {
  if (activeAudio) {
    activeAudio.pause()
    activeAudio = null
  }
  if (activeAudioUrl) {
    URL.revokeObjectURL(activeAudioUrl)
    activeAudioUrl = ''
  }
  previewPlaying.value = false
}

async function handlePreviewVoice() {
  if (props.kind !== 'tts' || previewBusy.value) return
  if (previewPlaying.value) {
    stopPreviewAudio()
    return
  }
  previewError.value = ''
  previewBusy.value = true
  try {
    const voice = (props.form.voice || 'bf_emma').trim()
    let blob: Blob
    try {
      blob = await requestBlob(speaklabApi.ttsVoiceSampleUrl(voice), { fallbackError: '试听失败' })
    } catch {
      blob = await speaklabApi.previewTtsVoice(voice)
    }
    stopPreviewAudio()
    const audioSrc = URL.createObjectURL(blob)
    activeAudioUrl = audioSrc
    const audio = new Audio(audioSrc)
    activeAudio = audio
    audio.onended = () => stopPreviewAudio()
    audio.onerror = () => {
      previewError.value = '音频播放失败'
      stopPreviewAudio()
    }
    previewPlaying.value = true
    await audio.play()
  } catch (err) {
    previewError.value = err instanceof Error ? err.message : '试听失败，请确认已启动 TTS 服务'
    stopPreviewAudio()
  } finally {
    previewBusy.value = false
  }
}

onBeforeUnmount(() => {
  stopPreviewAudio()
})
</script>

<template>
  <div class="comm-card sl-model-card">
    <div class="sl-card-head">
      <div>
        <h2>{{ title }}</h2>
        <p class="small muted" style="margin:4px 0 0">{{ description }}</p>
      </div>
      <span v-if="saveState && saveState !== 'idle'" class="sl-save-pill" :class="saveState">
        {{ saveState === 'saving' ? '正在保存…' : saveState === 'error' ? saveMessage || '保存失败' : saveMessage || '已自动保存' }}
      </span>
    </div>

    <!-- Single-click Word vs Sentence Target Switcher (TTS only) -->
    <div v-if="kind === 'tts'" class="sl-target-tabs" role="tablist" aria-label="音频生成对象">
      <button
        type="button"
        role="tab"
        class="sl-target-btn"
        :class="{ active: activeTtsTarget === 'word' }"
        :aria-selected="activeTtsTarget === 'word'"
        @click="activeTtsTarget = 'word'; windowsTestBanner = null"
      >
        <span class="sl-target-name">单词音频</span>
        <span class="sl-target-tag">{{ modeLabelOf(form.word_mode) }}</span>
      </button>
      <button
        type="button"
        role="tab"
        class="sl-target-btn"
        :class="{ active: activeTtsTarget === 'sentence' }"
        :aria-selected="activeTtsTarget === 'sentence'"
        @click="activeTtsTarget = 'sentence'; windowsTestBanner = null"
      >
        <span class="sl-target-name">句子音频</span>
        <span class="sl-target-tag">{{ modeLabelOf(form.sentence_mode) }}</span>
      </button>
    </div>

    <!-- Sliding Segmented Mode Selector -->
    <div class="sl-mode-slider" role="radiogroup" :aria-label="kind === 'tts' ? '音频生成方式' : '模型运行方式'">
      <div class="sl-mode-thumb" :style="sliderThumbStyle" aria-hidden="true" />
      <button
        v-for="opt in modeOptions"
        :key="opt.value"
        type="button"
        role="radio"
        class="sl-mode-opt"
        :class="{ active: currentMode === opt.value }"
        :aria-checked="currentMode === opt.value"
        :disabled="windowsTesting"
        @click="selectMode(opt.value)"
      >
        {{ opt.label }}
      </button>
    </div>

    <div v-if="windowsTesting" class="sl-test-banner info">
      正在自动检测 Windows 原生离线语音引擎…
    </div>
    <div v-else-if="windowsTestBanner" class="sl-test-banner" :class="windowsTestBanner.tone">
      {{ windowsTestBanner.text }}
    </div>

    <!-- Mode-Specific Content Panel -->
    <Transition name="sl-panel-swap" mode="out-in">
      <!-- 1. Windows Offline SAPI5 -->
      <div v-if="currentMode === 'windows_sapi'" key="windows_sapi" class="sl-mode-panel">
        <div class="sl-info-box">
          <div class="sl-info-main">
            <strong>Windows 原生离线生成（SAPI5）</strong>
            <p class="small muted">
              无需启动大模型、无需联网、零显存占用，直接调用系统内置语音离线生成并缓存 WAV 文件。
            </p>
          </div>
          <button
            type="button"
            class="sl-mini-tool"
            :disabled="windowsTesting"
            @click="retestWindowsSapi"
          >
            {{ windowsTesting ? '检测中…' : '重新检测' }}
          </button>
        </div>

        <div class="comm-form-row">
          <label>Windows 系统音色（已自动检测）</label>
          <div class="sl-voice-row">
            <select
              v-model="form.windows_voice"
              class="comm-select"
              :disabled="windowsVoicesLoading || !windowsVoices.length"
              @change="emitAutoSave"
            >
              <option v-if="!windowsVoices.length" value="">
                {{ windowsVoicesLoading ? '正在检测系统音色…' : '默认系统英语音色' }}
              </option>
              <option v-for="wv in windowsVoices" :key="wv.name" :value="wv.name">
                {{ wv.name }}（{{ wv.culture }} · {{ wv.gender === 'Male' ? '男声' : '女声' }}）
              </option>
            </select>
            <button
              type="button"
              class="sl-mini-tool sl-voice-preview-btn"
              :disabled="windowsPreviewBusy"
              @click="handlePreviewWindowsVoice"
            >
              <Icon :name="windowsPreviewPlaying ? 'pause' : 'volume'" :size="13" />
              <span>{{ windowsPreviewBusy ? '准备中…' : windowsPreviewPlaying ? '停止' : '试听' }}</span>
            </button>
          </div>
          <div v-if="windowsPreviewError" class="sl-voice-error">{{ windowsPreviewError }}</div>
        </div>
      </div>

      <!-- 2. Local Models (Built-in Default + User-added Custom Local Models) -->
      <div v-else-if="currentMode === 'local'" key="local" class="sl-mode-panel">
        <!-- Local Model Switcher + Add Button -->
        <div class="sl-local-list-bar">
          <div class="sl-local-pills">
            <button
              v-for="m in localModelsList"
              :key="m.id"
              type="button"
              class="sl-local-pill"
              :class="{ active: activeLocalModel.id === m.id && !addingLocalModel }"
              @click="selectLocalModel(m.id)"
            >
              <span>{{ m.name }}</span>
              <span class="sl-local-kind">{{ m.builtin ? '默认' : '自定义' }}</span>
            </button>
          </div>
          <button
            type="button"
            class="sl-mini-tool sl-add-local-btn"
            :class="{ active: addingLocalModel }"
            @click="addingLocalModel ? (addingLocalModel = false) : openAddLocalModel()"
          >
            {{ addingLocalModel ? '取消新增' : '+ 新增本地模型' }}
          </button>
        </div>

        <!-- Inline Add Custom Local Model Form -->
        <div v-if="addingLocalModel" class="sl-add-local-form">
          <div class="comm-grid-2">
            <div class="comm-form-row">
              <label>模型显示名称</label>
              <input v-model="newLocalDraft.name" class="comm-input" placeholder="如：Qwen3-TTS-1.7B" />
            </div>
            <div class="comm-form-row">
              <label>本机服务地址（Base URL）</label>
              <input v-model="newLocalDraft.base_url" class="comm-input" placeholder="http://127.0.0.1:8781" />
            </div>
          </div>

          <div class="comm-grid-2">
            <div class="comm-form-row">
              <label>模型名称</label>
              <input v-model="newLocalDraft.model" class="comm-input" placeholder="模型 ID 或名称" />
            </div>
            <div class="comm-form-row">
              <label>启动方式</label>
              <select v-model="newLocalDraft.launch_mode" class="comm-select">
                <option value="builtin">内置推理服务（local_server）</option>
                <option value="custom">自定义启动命令</option>
              </select>
            </div>
          </div>

          <template v-if="newLocalDraft.launch_mode === 'builtin'">
            <div class="comm-grid-2">
              <div class="comm-form-row">
                <label>Python 环境路径（可选）</label>
                <input v-model="newLocalDraft.python_path" class="comm-input" placeholder="D:\anaconda3\envs\...\python.exe" />
              </div>
              <div class="comm-form-row">
                <label>权重路径或仓库 ID（可选）</label>
                <input v-model="newLocalDraft.model_path" class="comm-input" placeholder="本地目录或 HuggingFace ID" />
              </div>
            </div>
            <div class="comm-grid-2">
              <div class="comm-form-row">
                <label>推理设备</label>
                <input v-model="newLocalDraft.device" class="comm-input" placeholder="cuda:0 / cpu" />
              </div>
              <div class="comm-form-row">
                <label>计算精度</label>
                <select v-model="newLocalDraft.dtype" class="comm-select">
                  <option value="bfloat16">bfloat16</option>
                  <option value="float16">float16</option>
                  <option value="float32">float32</option>
                  <option value="auto">auto</option>
                </select>
              </div>
            </div>
          </template>
          <div v-else class="comm-form-row">
            <label>自定义启动命令</label>
            <input v-model="newLocalDraft.custom_command" class="comm-input" placeholder="如：D:\envs\tts\python.exe -m my_server --port 8781" />
          </div>

          <div class="sl-panel-actions">
            <button type="button" class="primary-button" @click="confirmAddLocalModel">
              <Icon name="check" />添加并切换
            </button>
            <button type="button" class="secondary-button" @click="addingLocalModel = false">
              取消
            </button>
          </div>
        </div>

        <!-- Selected Model Details: Locked Default vs Editable Custom -->
        <template v-else>
          <div v-if="activeLocalModel.builtin" class="sl-default-badge-row">
            <span class="sl-default-lock">系统默认 · 参数已锁定</span>
            <span class="sl-default-spec">
              {{ activeLocalModel.model }} · {{ activeLocalModel.base_url }} · 自动 GPU 加速
            </span>
          </div>

          <div v-else class="sl-custom-local-box">
            <div class="sl-custom-head">
              <span class="sl-default-lock">自定义模型参数（修改后自动保存）</span>
              <button type="button" class="sl-mini-tool danger" @click="deleteActiveCustomModel">
                删除此模型
              </button>
            </div>
            <div class="comm-grid-2">
              <div class="comm-form-row">
                <label>本机服务地址（Base URL）</label>
                <input v-model="form.base_url" class="comm-input" @change="syncCustomModelEdits" />
              </div>
              <div class="comm-form-row">
                <label>模型名称</label>
                <input v-model="form.model" class="comm-input" @change="syncCustomModelEdits" />
              </div>
            </div>
            <div class="comm-form-row">
              <label>启动方式</label>
              <select v-model="form.launch_mode" class="comm-select" @change="syncCustomModelEdits">
                <option value="builtin">内置推理服务（local_server）</option>
                <option value="custom">自定义启动命令</option>
              </select>
            </div>
            <template v-if="form.launch_mode === 'builtin'">
              <div class="comm-grid-2">
                <div class="comm-form-row">
                  <label>Python 环境路径</label>
                  <input v-model="form.python_path" class="comm-input" @change="syncCustomModelEdits" />
                </div>
                <div class="comm-form-row">
                  <label>权重路径或仓库 ID</label>
                  <input v-model="form.model_path" class="comm-input" @change="syncCustomModelEdits" />
                </div>
              </div>
              <div class="comm-grid-2">
                <div class="comm-form-row">
                  <label>推理设备</label>
                  <input v-model="form.device" class="comm-input" @change="syncCustomModelEdits" />
                </div>
                <div class="comm-form-row">
                  <label>计算精度</label>
                  <select v-model="form.dtype" class="comm-select" @change="syncCustomModelEdits">
                    <option value="bfloat16">bfloat16</option>
                    <option value="float16">float16</option>
                    <option value="float32">float32</option>
                    <option value="auto">auto</option>
                  </select>
                </div>
              </div>
            </template>
            <div v-else class="comm-form-row">
              <label>自定义启动命令</label>
              <input v-model="form.custom_command" class="comm-input" @change="syncCustomModelEdits" />
            </div>
          </div>

          <!-- Live Monitor Card -->
          <div class="sl-monitor-box" :class="stateMeta.tone">
            <div class="sl-monitor-head">
              <div class="sl-monitor-identity">
                <span class="sl-state-pill" :class="stateMeta.tone">
                  <span class="sl-state-dot" :class="[stateMeta.tone, { pulse: runtimeStatus?.state === 'starting' || runtimeStatus?.state === 'running' }]" />
                  <span>{{ stateMeta.label }}</span>
                </span>
                <span class="sl-source-chip">{{ runtimeSourceText }}</span>
              </div>

              <div class="sl-monitor-tools">
                <button type="button" class="sl-util-btn" :disabled="actionBusy" title="刷新运行状态" @click="$emit('refreshStatus')">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M21 12a9 9 0 1 1-2.64-6.36" />
                    <path d="M21 3v6h-6" />
                  </svg>
                  <span>刷新</span>
                </button>
                <button
                  type="button"
                  class="sl-util-btn"
                  :class="{ active: logOpen }"
                  @click="logOpen = !logOpen"
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <polyline points="4 17 10 11 4 5" />
                    <line x1="12" y1="19" x2="20" y2="19" />
                  </svg>
                  <span>{{ logOpen ? '收起日志' : '日志' }}</span>
                </button>
              </div>
            </div>

            <div v-if="runtimeHint" class="sl-monitor-hint" :class="{ error: runtimeStatus?.state === 'error', starting: runtimeStatus?.state === 'starting' }">
              {{ runtimeHint }}
            </div>

            <Transition name="sl-log-slide">
              <pre v-if="logOpen" class="sl-monitor-log">{{ runtimeStatus?.log_tail || '暂无启动日志（点击「启动本地模型」后将在此实时显示）' }}</pre>
            </Transition>

            <div class="sl-monitor-footer">
              <span class="sl-monitor-summary">
                {{ activeLocalModel.name }} · {{ activeLocalModel.base_url }}
              </span>
              <button
                v-if="runtimeStatus?.managed && (runtimeStatus?.state === 'running' || runtimeStatus?.state === 'starting')"
                type="button"
                class="sl-monitor-cta sl-stop-btn"
                :disabled="busy || actionBusy"
                @click="$emit('stop')"
              >
                <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <rect x="6" y="6" width="12" height="12" rx="2" />
                </svg>
                <span>停止本地模型</span>
              </button>
              <button
                v-else-if="runtimeStatus?.external && runtimeStatus?.state === 'running'"
                type="button"
                class="sl-monitor-cta sl-ext-btn"
                disabled
              >
                外部服务运行中
              </button>
              <button
                v-else
                type="button"
                class="sl-monitor-cta sl-start-btn"
                :disabled="busy || actionBusy || !isLocalUrl"
                @click="$emit('start')"
              >
                <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <path d="M8 5.5v13l10-6.5-10-6.5Z" />
                </svg>
                <span>{{ actionBusy ? '正在拉起…' : '启动本地模型' }}</span>
              </button>
            </div>
          </div>

          <div v-if="kind === 'tts'" class="comm-grid-2">
            <div class="comm-form-row">
              <label>默认音色（Voice）</label>
              <div class="sl-voice-row">
                <select v-model="voiceAccent" class="comm-select sl-accent-select" aria-label="筛选口音">
                  <option value="uk">英式</option>
                  <option value="us">美式</option>
                </select>
                <select v-model="selectedVoicePreset" class="comm-select" aria-label="选择默认音色">
                  <option v-for="v in filteredVoices" :key="v.value" :value="v.value">
                    {{ v.label }}
                  </option>
                </select>
                <button
                  type="button"
                  class="sl-mini-tool sl-voice-preview-btn"
                  :disabled="previewBusy"
                  @click="handlePreviewVoice"
                >
                  <Icon :name="previewPlaying ? 'pause' : 'volume'" :size="13" />
                  <span>{{ previewBusy ? '合成中…' : previewPlaying ? '停止' : '试听' }}</span>
                </button>
              </div>
              <div v-if="previewError" class="sl-voice-error">{{ previewError }}</div>
            </div>

            <div class="comm-form-row">
              <label>生成语速（默认 0.90，范围 0.50–2.00）</label>
              <input
                v-model.number="form.speed"
                type="number"
                min="0.5"
                max="2.0"
                step="0.05"
                class="comm-input"
                @change="emitAutoSave"
              />
            </div>
          </div>
        </template>
      </div>

      <!-- 3. Remote / External API Call -->
      <div v-else key="remote_api" class="sl-mode-panel">
        <div class="comm-grid-2">
          <div class="comm-form-row">
            <label>服务地址（Base URL）</label>
            <input
              v-model="form.base_url"
              class="comm-input"
              placeholder="https://api.example.com"
              @change="emitAutoSave"
            />
          </div>
          <div class="comm-form-row">
            <label>超时时间（秒）</label>
            <input
              v-model.number="form.timeout"
              type="number"
              min="5"
              max="300"
              class="comm-input"
              @change="emitAutoSave"
            />
          </div>
        </div>

        <div class="comm-grid-2">
          <div class="comm-form-row">
            <label>模型名称</label>
            <input
              v-model="form.model"
              class="comm-input"
              :placeholder="kind === 'tts' ? 'tts-1 / kokoro' : 'whisper-1'"
              @change="emitAutoSave"
            />
          </div>
          <div class="comm-form-row">
            <label>API Key（{{ form.has_key ? '已保存密钥，留空不变' : '可留空' }}）</label>
            <input
              v-model="form.api_key"
              type="password"
              class="comm-input"
              placeholder="输入密钥后自动保存"
              @change="emitAutoSave"
            />
          </div>
        </div>

        <div v-if="kind === 'tts'" class="comm-grid-2">
          <div class="comm-form-row">
            <label>默认音色（Voice）</label>
            <input v-model="form.voice" class="comm-input" placeholder="bf_emma / alloy" @change="emitAutoSave" />
          </div>
          <div class="comm-form-row">
            <label>生成语速（默认 0.90，范围 0.50–2.00）</label>
            <input
              v-model.number="form.speed"
              type="number"
              min="0.5"
              max="2.0"
              step="0.05"
              class="comm-input"
              @change="emitAutoSave"
            />
          </div>
        </div>

        <div class="sl-panel-actions sl-panel-actions-right">
          <button class="secondary-button" :disabled="busy || actionBusy" @click="$emit('test')">
            测试 {{ shortTag }} 接口连通性
          </button>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.sl-card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.sl-card-head h2 {
  margin: 0;
}
.sl-save-pill {
  flex-shrink: 0;
  font-size: 11.5px;
  font-weight: 600;
  padding: 3px 10px;
  border-radius: 999px;
  border: 1px solid transparent;
}
.sl-save-pill.saving {
  background: #fdf3df;
  color: #965b12;
  border-color: #edd29d;
}
.sl-save-pill.saved {
  background: #e6f4ea;
  color: #1c5b43;
  border-color: #bfe0c9;
}
.sl-save-pill.error {
  background: #fdecec;
  color: #a12c2c;
  border-color: #f2c0c0;
}

/* Single-click Target Switcher (Word vs Sentence) */
.sl-target-tabs {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-bottom: 10px;
}
.sl-target-btn {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid #d7e2cf;
  background: #f8faf5;
  color: var(--ink);
  cursor: pointer;
  transition: background-color 160ms ease, border-color 160ms ease, box-shadow 160ms ease;
}
.sl-target-btn:hover {
  border-color: #b5cbb0;
  background: #f2f7ee;
}
.sl-target-btn.active {
  background: #ebf5ed;
  border-color: var(--green);
  box-shadow: 0 0 0 1px rgba(35, 91, 75, 0.14);
}
.sl-target-name {
  font-size: 13px;
  font-weight: 700;
}
.sl-target-tag {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(35, 91, 75, 0.1);
  color: var(--green);
}

/* Animated Sliding Mode Selector */
.sl-mode-slider {
  position: relative;
  display: flex;
  align-items: center;
  padding: 4px;
  border-radius: 12px;
  background: #eef2e8;
  border: 1px solid #d8e1cf;
  margin-bottom: 12px;
  user-select: none;
}
.sl-mode-thumb {
  position: absolute;
  top: 4px;
  bottom: 4px;
  left: 4px;
  border-radius: 9px;
  background: #ffffff;
  box-shadow: 0 2px 6px rgba(20, 50, 40, 0.1), 0 0 0 1px rgba(35, 91, 75, 0.08);
  transition: transform 280ms cubic-bezier(0.16, 1, 0.3, 1), width 240ms ease;
  pointer-events: none;
}
.sl-mode-opt {
  position: relative;
  z-index: 1;
  flex: 1;
  min-width: 0;
  height: 32px;
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  border-radius: 8px;
  transition: color 180ms ease;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sl-mode-opt.active {
  color: var(--green);
}
.sl-mode-opt:disabled {
  cursor: wait;
}

.sl-test-banner {
  margin-bottom: 10px;
  padding: 7px 11px;
  border-radius: 8px;
  font-size: 12px;
  font-weight: 500;
}
.sl-test-banner.info {
  background: #fdf3df;
  color: #965b12;
  border: 1px solid #edd29d;
}
.sl-test-banner.ok {
  background: #e6f4ea;
  color: #1c5b43;
  border: 1px solid #bfe0c9;
}
.sl-test-banner.error {
  background: #fdecec;
  color: #a12c2c;
  border: 1px solid #f2c0c0;
}

.sl-mode-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.sl-local-list-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.sl-local-pills {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.sl-local-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: 9px;
  border: 1px solid #d5e0cd;
  background: #f7f9f4;
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 150ms ease, border-color 150ms ease;
}
.sl-local-pill:hover {
  border-color: #afc6a9;
}
.sl-local-pill.active {
  background: #e8f3ea;
  border-color: var(--green);
  color: var(--green);
}
.sl-local-kind {
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 999px;
  background: rgba(35, 91, 75, 0.1);
}
.sl-add-local-btn {
  font-weight: 600;
  color: var(--green);
}

.sl-add-local-form,
.sl-custom-local-box {
  padding: 10px 12px;
  border-radius: 10px;
  background: #fafbf7;
  border: 1px solid #dce5d3;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sl-custom-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.sl-info-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border-radius: 10px;
  background: #f5f9f3;
  border: 1px solid #d5e3cf;
}
.sl-info-main p {
  margin: 4px 0 0;
}

.sl-default-badge-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 11px;
  border-radius: 9px;
  background: #f5f8f2;
  border: 1px solid #dce5d3;
}
.sl-default-lock {
  font-size: 11px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(35, 91, 75, 0.12);
  color: var(--green);
}
.sl-default-spec {
  font-size: 12px;
  color: var(--muted);
}

.sl-panel-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 4px;
}
.sl-panel-actions-right {
  justify-content: flex-end;
}

.sl-panel-swap-enter-active {
  transition: opacity 200ms ease, transform 220ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-panel-swap-leave-active {
  transition: opacity 130ms ease;
}
.sl-panel-swap-enter-from {
  opacity: 0;
  transform: translateY(4px);
}
.sl-panel-swap-leave-to {
  opacity: 0;
}

.sl-monitor-box {
  padding: 12px 14px;
  border-radius: 12px;
  background: linear-gradient(180deg, #fafcf8 0%, #f3f7ee 100%);
  border: 1px solid #d5e0cd;
  display: flex;
  flex-direction: column;
  gap: 10px;
  transition: border-color 180ms ease, box-shadow 180ms ease;
}
.sl-monitor-box.green {
  border-color: #b7d7c0;
  box-shadow: 0 2px 10px rgba(28, 91, 67, 0.06);
}
.sl-monitor-box.amber {
  border-color: #e9cf9a;
}
.sl-monitor-box.red {
  border-color: #ebbaba;
}
.sl-monitor-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.sl-monitor-identity {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  min-width: 0;
}
.sl-state-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  border: 1px solid transparent;
}
.sl-state-pill.green {
  background: #e6f4ea;
  color: #1c5b43;
  border-color: #bfe0c9;
}
.sl-state-pill.amber {
  background: #fdf3df;
  color: #965b12;
  border-color: #edd29d;
}
.sl-state-pill.red {
  background: #fdecec;
  color: #a12c2c;
  border-color: #f2c0c0;
}
.sl-state-pill.neutral {
  background: #edf0ea;
  color: #54645a;
  border-color: #d7ded2;
}
.sl-state-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
}
.sl-state-dot.pulse {
  animation: slMonitorPulse 1.5s infinite ease-in-out;
}
@keyframes slMonitorPulse {
  0%, 100% { opacity: 0.55; transform: scale(0.92); }
  50% { opacity: 1; transform: scale(1.18); }
}
.sl-source-chip {
  font-size: 11.5px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.sl-monitor-tools {
  display: flex;
  align-items: center;
  gap: 6px;
}
.sl-util-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 27px;
  padding: 0 9px;
  border-radius: 7px;
  border: 1px solid #d5e0cd;
  background: rgba(255, 255, 255, 0.85);
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.sl-util-btn svg {
  width: 12px;
  height: 12px;
}
.sl-util-btn:hover:not(:disabled),
.sl-util-btn.active {
  background: #e9f2e4;
  border-color: #b4c8ab;
  color: var(--green);
}
.sl-mini-tool {
  border: 1px solid #d1dcc8;
  background: #fff;
  color: var(--muted);
  border-radius: 6px;
  padding: 3px 9px;
  font-size: 11.5px;
  cursor: pointer;
}
.sl-mini-tool.danger {
  color: #a12c2c;
  border-color: #ecc6c6;
}
.sl-mini-tool:hover:not(:disabled),
.sl-mini-tool.active {
  background: #e9f1e2;
  border-color: #b4c8ab;
  color: var(--green);
}
.sl-monitor-hint {
  font-size: 12px;
  line-height: 1.5;
  color: var(--muted);
  padding: 6px 10px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.68);
  border-left: 3px solid #c3d1bc;
  overflow-wrap: anywhere;
}
.sl-monitor-hint.starting {
  border-left-color: #d99b38;
  color: #8b5511;
}
.sl-monitor-hint.error {
  border-left-color: #c84b4b;
  background: #fdf2f2;
  color: #a12c2c;
}
.sl-monitor-log {
  margin: 0;
  padding: 9px 11px;
  border-radius: 8px;
  background: #172722;
  color: #e6efe9;
  font-family: Consolas, 'Courier New', monospace;
  font-size: 11.5px;
  line-height: 1.5;
  max-height: 150px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
}
.sl-monitor-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 9px;
  border-top: 1px dashed rgba(35, 91, 75, 0.14);
}
.sl-monitor-summary {
  font-size: 11.5px;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}
.sl-log-slide-enter-active {
  transition: opacity 180ms ease, transform 200ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-log-slide-leave-active {
  transition: opacity 120ms ease;
}
.sl-log-slide-enter-from {
  opacity: 0;
  transform: translateY(-4px);
}
.sl-log-slide-leave-to {
  opacity: 0;
}
.sl-monitor-cta {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 15px;
  border-radius: 9px;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  transition: transform 140ms ease, box-shadow 160ms ease, background-color 150ms ease;
}
.sl-monitor-cta svg {
  width: 13px;
  height: 13px;
}
.sl-monitor-cta:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.sl-start-btn {
  border: 1px solid #1e5243;
  color: #ffffff;
  background: linear-gradient(135deg, #2b6f5b 0%, #1e5445 100%);
  box-shadow:
    0 4px 12px rgba(30, 84, 69, 0.24),
    inset 0 1px 0 rgba(255, 255, 255, 0.18);
}
.sl-start-btn:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow:
    0 6px 16px rgba(30, 84, 69, 0.3),
    inset 0 1px 0 rgba(255, 255, 255, 0.22);
}
.sl-start-btn:active:not(:disabled) {
  transform: translateY(0);
}
.sl-stop-btn {
  border: 1px solid #dfaba4;
  color: #9c382a;
  background: #fdf3f1;
}
.sl-stop-btn:hover:not(:disabled) {
  background: #fae4e0;
}
.sl-ext-btn {
  border: 1px solid #d7ded2;
  color: var(--muted);
  background: #edf0ea;
}
.sl-voice-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.sl-voice-row .comm-select {
  flex: 1;
  min-width: 0;
}
.sl-voice-row .comm-select.sl-accent-select {
  flex: 0 0 72px;
  width: 72px;
}
.sl-voice-preview-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 36px;
  padding: 0 12px;
  font-size: 12.5px;
  font-weight: 600;
  flex-shrink: 0;
}
.sl-voice-error {
  margin-top: 5px;
  font-size: 12px;
  color: #a12c2c;
}

@media (prefers-reduced-motion: reduce) {
  .sl-mode-thumb,
  .sl-panel-swap-enter-active,
  .sl-panel-swap-leave-active {
    transition: none;
  }
}
</style>

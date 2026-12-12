<script setup lang="ts">
import { ref, onMounted, onActivated, onDeactivated, onBeforeUnmount } from 'vue'
import type {
  AppUpdateCheckResult,
  AppUpdateStatus,
  MediaSummary,
  PdfModelsStatus,
  RemoteAuthStatus,
  SyncSettings,
} from '../../../api/community-types'
import type { AnswerModelSettings } from '../../../api/answer-types'
import { communityApi } from '../../../api/modules/community'
import { answersApi } from '../../../api/modules/answers'
import {
  speaklabApi,
  type SpeakLabModelsConfig,
  type SpeakLabModelsStatus,
} from '../../../api/modules/speaklab'
import { showPopup } from '../../../composables/useFeedbackPopup'
import Icon from '../../../components/Icon.vue'
import GithubAuthArt from '../../../components/GithubAuthArt.vue'
import AppUpdateCard from './components/AppUpdateCard.vue'
import PdfModelCard, { type PdfModelFormState } from './components/PdfModelCard.vue'
import SpeechModelCard, { type SpeechModelFormState } from './components/SpeechModelCard.vue'
import './styles/community.css'

const syncForm = ref<SyncSettings | null>(null)
const remoteAuth = ref<RemoteAuthStatus | null>(null)
const manualAccessKey = ref('')
const mediaSum = ref<MediaSummary | null>(null)
const appUpdateStatus = ref<AppUpdateStatus | null>(null)
const appUpdateCheck = ref<AppUpdateCheckResult | null>(null)
const appUpdateChecking = ref(false)
const appUpdateApplying = ref(false)
const appUpdateRollingBack = ref(false)
const appUpdateSaveState = ref<'idle' | 'saving' | 'saved' | 'error'>('idle')
const appUpdateSaveMessage = ref('')
const appUpdateBanner = ref<{ tone: 'ok' | 'error' | 'info'; text: string } | null>(null)
const pdfModels = ref<PdfModelsStatus | null>(null)
const pdfDetecting = ref(false)
const pdfTesting = ref(false)
const pdfSaveState = ref<'idle' | 'saving' | 'saved' | 'error'>('idle')
const pdfSaveMessage = ref('')
const pdfTestBanner = ref<{ tone: 'ok' | 'error' | 'info'; text: string } | null>(null)
const pdfForm = ref<PdfModelFormState>({
  mode: 'builtin',
  local_engine: 'mineru',
  python_executable: '',
  base_url: '',
  model: 'mineru',
  timeout: 120,
  has_key: false,
  api_key: '',
  clear_key: false,
})

const aiForm = ref<AnswerModelSettings & { api_key: string; clear_key: boolean }>({
  provider: 'compatible',
  base_url: '',
  model: '',
  timeout: 120,
  has_key: false,
  api_key: '',
  clear_key: false,
})

const ttsForm = ref<SpeechModelFormState>({
  provider: 'http_compatible',
  word_mode: 'windows_sapi',
  sentence_mode: 'local',
  windows_voice: '',
  active_local_model_id: 'builtin-kokoro',
  local_models: [],
  base_url: 'http://127.0.0.1:8880',
  model: 'kokoro',
  voice: 'bf_emma',
  speed: 0.9,
  device: 'cuda:0',
  dtype: 'bfloat16',
  timeout: 60,
  has_key: false,
  api_key: '',
  clear_key: false,
  launch_mode: 'builtin',
  python_path: '',
  model_path: '',
  custom_command: '',
})

const asrForm = ref<SpeechModelFormState>({
  provider: 'http_compatible',
  mode: 'local',
  active_local_model_id: 'builtin-qwen3-asr',
  local_models: [],
  base_url: 'http://127.0.0.1:8782',
  model: 'Qwen3-ASR-0.6B',
  device: 'cuda:0',
  dtype: 'bfloat16',
  timeout: 60,
  has_key: false,
  api_key: '',
  clear_key: false,
  launch_mode: 'builtin',
  python_path: '',
  model_path: '',
  custom_command: '',
})

const speechStatus = ref<SpeakLabModelsStatus | null>(null)
const speechActionBusy = ref<{ tts: boolean; asr: boolean }>({ tts: false, asr: false })
const speechSaveState = ref<{ tts: 'idle' | 'saving' | 'saved' | 'error'; asr: 'idle' | 'saving' | 'saved' | 'error' }>({
  tts: 'idle',
  asr: 'idle',
})
const speechSaveMessage = ref<{ tts: string; asr: string }>({ tts: '', asr: '' })
const busy = ref(false)
let statusTimer: number | null = null
let activeMonitor = false

function applySpeechModels(cfg: SpeakLabModelsConfig) {
  ttsForm.value = {
    provider: cfg.tts.provider,
    word_mode: cfg.tts.word_mode || 'windows_sapi',
    sentence_mode: cfg.tts.sentence_mode || 'local',
    windows_voice: cfg.tts.windows_voice || '',
    active_local_model_id: cfg.tts.active_local_model_id || 'builtin-kokoro',
    local_models: cfg.tts.local_models ? cfg.tts.local_models.map((m) => ({ ...m })) : [],
    base_url: cfg.tts.base_url || '',
    model: cfg.tts.model || '',
    voice: cfg.tts.voice || 'bf_emma',
    speed: cfg.tts.speed ?? 0.9,
    device: cfg.tts.device || 'cuda:0',
    dtype: cfg.tts.dtype || 'bfloat16',
    timeout: cfg.tts.timeout || 60,
    has_key: Boolean(cfg.tts.has_key),
    api_key: '',
    clear_key: false,
    launch_mode: cfg.tts.launch_mode || 'builtin',
    python_path: cfg.tts.python_path || '',
    model_path: cfg.tts.model_path || '',
    custom_command: cfg.tts.custom_command || '',
  }
  asrForm.value = {
    provider: cfg.asr.provider,
    mode: cfg.asr.mode || 'local',
    active_local_model_id: cfg.asr.active_local_model_id || 'builtin-qwen3-asr',
    local_models: cfg.asr.local_models ? cfg.asr.local_models.map((m) => ({ ...m })) : [],
    base_url: cfg.asr.base_url || '',
    model: cfg.asr.model || '',
    device: cfg.asr.device || 'cuda:0',
    dtype: cfg.asr.dtype || 'bfloat16',
    timeout: cfg.asr.timeout || 60,
    has_key: Boolean(cfg.asr.has_key),
    api_key: '',
    clear_key: false,
    launch_mode: cfg.asr.launch_mode || 'builtin',
    python_path: cfg.asr.python_path || '',
    model_path: cfg.asr.model_path || '',
    custom_command: cfg.asr.custom_command || '',
  }
}

function clearStatusPoll() {
  if (statusTimer !== null) {
    window.clearTimeout(statusTimer)
    statusTimer = null
  }
}

function scheduleStatusPoll() {
  clearStatusPoll()
  if (!activeMonitor) return
  const isStarting =
    speechStatus.value?.tts.state === 'starting' ||
    speechStatus.value?.asr.state === 'starting'
  statusTimer = window.setTimeout(() => {
    void refreshSpeechStatus()
  }, isStarting ? 1500 : 5000)
}

async function refreshSpeechStatus() {
  try {
    speechStatus.value = await speaklabApi.getModelsStatus()
  } catch {
    // Keep last known status during background poll
  } finally {
    scheduleStatusPoll()
  }
}

function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`
}

async function loadAll() {
  const onLoadError = (e: unknown) => {
    void showPopup('error', '读取设置失败', (e as Error).message)
  }

  void communityApi
    .getSyncSettings()
    .then((s) => {
      if (!s.local_sync_available) {
        s.mode = 'remote_http'
      }
      syncForm.value = s
    })
    .catch(onLoadError)

  void communityApi
    .getRemoteAuthStatus(false)
    .then((auth) => {
      remoteAuth.value = auth
    })
    .catch(() => {})

  void communityApi
    .mediaSummary()
    .then((m) => {
      mediaSum.value = m
    })
    .catch(onLoadError)

  void communityApi
    .getPdfModels()
    .then((res) => {
      applyPdfModels(res)
    })
    .catch(() => {})

  void communityApi
    .getAppUpdateStatus()
    .then((st) => {
      appUpdateStatus.value = st
    })
    .catch(() => {})

  void answersApi
    .settings()
    .then((ai) => {
      aiForm.value = { ...ai, api_key: '', clear_key: false }
    })
    .catch(onLoadError)

  void speaklabApi
    .getModelsConfig()
    .then((speechModels) => {
      applySpeechModels(speechModels)
    })
    .catch(onLoadError)

  void speaklabApi
    .getModelsStatus()
    .then((status) => {
      speechStatus.value = status
      scheduleStatusPoll()
    })
    .catch(() => {
      scheduleStatusPoll()
    })
}

const DEFAULT_REMOTE_RELEASE_URL = 'https://api.2270164.xyz'
const DEFAULT_REMOTE_INBOX_URL = 'https://api.2270164.xyz/inbox'

function onSyncModeChange() {
  if (!syncForm.value) return
  if (syncForm.value.mode === 'remote_http') {
    if (!syncForm.value.release_base_url?.trim()) {
      syncForm.value.release_base_url = DEFAULT_REMOTE_RELEASE_URL
    }
    if (!syncForm.value.inbox_api_url?.trim()) {
      syncForm.value.inbox_api_url = DEFAULT_REMOTE_INBOX_URL
    }
  } else if (syncForm.value.mode === 'local_dir') {
    if (!syncForm.value.releases_dir?.trim()) {
      syncForm.value.releases_dir = '../四六级试卷管理系统/data/releases/current'
    }
    if (!syncForm.value.inbox_dir?.trim()) {
      syncForm.value.inbox_dir = '../四六级试卷管理系统/data/remote_inbox'
    }
  } else if (syncForm.value.mode === 'local_http') {
    if (!syncForm.value.admin_base_url?.trim()) {
      syncForm.value.admin_base_url = 'http://127.0.0.1:8766'
    }
  }
}

function resetRemoteSyncUrls() {
  if (!syncForm.value) return
  syncForm.value.release_base_url = DEFAULT_REMOTE_RELEASE_URL
  syncForm.value.inbox_api_url = DEFAULT_REMOTE_INBOX_URL
}

async function saveSync() {
  if (!syncForm.value) return
  busy.value = true
  try {
    syncForm.value = await communityApi.saveSyncSettings(syncForm.value)
    await showPopup('success', '同步设置已保存', '同步通道与匿名遥测设置已保存。')
  } catch (e) {
    await showPopup('error', '保存同步设置失败', (e as Error).message)
  } finally {
    busy.value = false
  }
}

async function testSync() {
  busy.value = true
  try {
    if (syncForm.value) await communityApi.saveSyncSettings(syncForm.value)
    const res = await communityApi.testSyncSettings()
    await showPopup(
      res.ok ? 'success' : 'warn',
      res.ok ? '同步通道连通性正常' : '同步通道连接异常',
      res.message,
    )
  } catch (e) {
    await showPopup('error', '测试同步通道失败', (e as Error).message)
  } finally {
    busy.value = false
  }
}

async function refreshRemoteAuth(verify = true) {
  busy.value = true
  try {
    const res = await communityApi.getRemoteAuthStatus(verify)
    remoteAuth.value = res
    if (verify && res.verified) {
      await showPopup(
        res.verified.ok ? 'success' : 'warn',
        res.verified.ok ? '密钥验证通过' : '密钥校验未通过',
        res.verified.message,
      )
    }
  } catch (e) {
    await showPopup('error', '检查密钥状态失败', (e as Error).message)
  } finally {
    busy.value = false
  }
}

async function startGithubStarAuth() {
  if (!syncForm.value) return
  busy.value = true
  try {
    syncForm.value = await communityApi.saveSyncSettings(syncForm.value)
    const { login_url } = await communityApi.getRemoteAuthLoginUrl()
    window.open(login_url, '_blank', 'noopener')
  } catch (e) {
    await showPopup('error', '无法启动 GitHub 验证', (e as Error).message)
  } finally {
    busy.value = false
  }
}

async function saveManualAccessKey() {
  const key = manualAccessKey.value.trim()
  if (!key) {
    await showPopup('warn', '请输入访问密钥', '请先粘贴从 GitHub 验证页复制的访问密钥。')
    return
  }
  busy.value = true
  try {
    if (syncForm.value) {
      syncForm.value = await communityApi.saveSyncSettings(syncForm.value)
    }
    const res = await communityApi.saveRemoteAuthKey({ access_key: key })
    remoteAuth.value = res
    manualAccessKey.value = ''
    if (res.verified && !res.verified.ok) {
      await showPopup('warn', '密钥已保存但校验未通过', res.verified.message)
    } else {
      await showPopup('success', '访问密钥已保存', res.verified?.message || '访问密钥已保存到本地配置。')
    }
  } catch (e) {
    await showPopup('error', '保存访问密钥失败', (e as Error).message)
  } finally {
    busy.value = false
  }
}

async function clearRemoteAccessKey() {
  busy.value = true
  try {
    remoteAuth.value = await communityApi.saveRemoteAuthKey({ clear: true })
    await showPopup('success', '已清除密钥', '本地保存的云端访问密钥已清除。')
  } catch (e) {
    await showPopup('error', '清除密钥失败', (e as Error).message)
  } finally {
    busy.value = false
  }
}

function onAuthWindowMessage(ev: MessageEvent) {
  if (ev.data && typeof ev.data === 'object' && ev.data.type === 'etc46-auth-ok') {
    void refreshRemoteAuth(true)
  }
}

async function saveAppUpdateGateway(url: string) {
  appUpdateSaveState.value = 'saving'
  appUpdateSaveMessage.value = ''
  try {
    appUpdateStatus.value = await communityApi.saveAppUpdateConfig({ update_base_url: url })
    appUpdateSaveState.value = 'saved'
    appUpdateSaveMessage.value = '已自动保存'
  } catch (e) {
    appUpdateSaveState.value = 'error'
    appUpdateSaveMessage.value = (e as Error).message
  }
}

async function checkAppUpdate() {
  if (appUpdateChecking.value) return
  appUpdateChecking.value = true
  appUpdateBanner.value = null
  try {
    const res = await communityApi.checkAppUpdate()
    appUpdateCheck.value = res
    appUpdateStatus.value = await communityApi.getAppUpdateStatus()
    appUpdateBanner.value = {
      tone: res.update_available ? 'info' : 'ok',
      text: res.message,
    }
  } catch (e) {
    appUpdateBanner.value = {
      tone: 'error',
      text: (e as Error).message || '检查软件更新失败',
    }
  } finally {
    appUpdateChecking.value = false
  }
}

async function applyAppUpdate() {
  if (appUpdateApplying.value) return
  appUpdateApplying.value = true
  appUpdateBanner.value = null
  try {
    const res = await communityApi.applyAppUpdate()
    appUpdateStatus.value = await communityApi.getAppUpdateStatus()
    appUpdateCheck.value = null
    appUpdateBanner.value = {
      tone: 'ok',
      text: res.message,
    }
  } catch (e) {
    appUpdateBanner.value = {
      tone: 'error',
      text: (e as Error).message || '拉取增量更新失败',
    }
  } finally {
    appUpdateApplying.value = false
  }
}

async function rollbackAppUpdate() {
  if (appUpdateRollingBack.value) return
  appUpdateRollingBack.value = true
  appUpdateBanner.value = null
  try {
    const res = await communityApi.rollbackAppUpdate()
    appUpdateStatus.value = await communityApi.getAppUpdateStatus()
    appUpdateCheck.value = null
    appUpdateBanner.value = {
      tone: 'ok',
      text: res.message,
    }
  } catch (e) {
    appUpdateBanner.value = {
      tone: 'error',
      text: (e as Error).message || '回滚版本失败',
    }
  } finally {
    appUpdateRollingBack.value = false
  }
}

function applyPdfModels(res: PdfModelsStatus) {
  pdfModels.value = res
  pdfForm.value = {
    mode: res.config.mode || 'builtin',
    local_engine: res.config.local_engine || 'mineru',
    python_executable: res.config.python_executable || '',
    base_url: res.config.base_url || '',
    model: res.config.model || 'mineru',
    timeout: res.config.timeout || 120,
    has_key: Boolean(res.config.has_key),
    api_key: '',
    clear_key: false,
  }
}

async function autoSavePdfModels() {
  pdfSaveState.value = 'saving'
  pdfSaveMessage.value = ''
  try {
    const res = await communityApi.savePdfModels({
      mode: pdfForm.value.mode,
      local_engine: pdfForm.value.local_engine,
      python_executable: pdfForm.value.python_executable,
      base_url: pdfForm.value.base_url,
      model: pdfForm.value.model,
      timeout: pdfForm.value.timeout,
      api_key: pdfForm.value.api_key || undefined,
      clear_key: pdfForm.value.clear_key,
    })
    applyPdfModels(res)
    pdfSaveState.value = 'saved'
    pdfSaveMessage.value = '已自动保存'
  } catch (e) {
    pdfSaveState.value = 'error'
    pdfSaveMessage.value = (e as Error).message
  }
}

async function detectPdfModels() {
  pdfDetecting.value = true
  pdfTestBanner.value = null
  try {
    const res = await communityApi.detectPdfModels()
    applyPdfModels(res)
    const activeEngine =
      pdfForm.value.mode === 'builtin'
        ? { label: 'RapidOCR', info: res.rapidocr }
        : pdfForm.value.local_engine === 'marker'
          ? { label: 'Marker', info: res.marker }
          : { label: 'MinerU', info: res.mineru }
    pdfTestBanner.value = {
      tone: activeEngine.info.available ? 'ok' : 'error',
      text: `${activeEngine.label}：${activeEngine.info.message}`,
    }
  } catch (e) {
    pdfTestBanner.value = {
      tone: 'error',
      text: (e as Error).message || '检测 PDF 模型失败',
    }
  } finally {
    pdfDetecting.value = false
  }
}

async function testPdfModelApi() {
  if (pdfTesting.value) return
  pdfTesting.value = true
  pdfTestBanner.value = null
  try {
    await autoSavePdfModels()
    const res = await communityApi.testPdfModels()
    pdfTestBanner.value = {
      tone: res.ok ? 'ok' : 'error',
      text: res.message || (res.ok ? 'PDF 识别接口连接正常' : 'PDF 识别接口连接异常'),
    }
  } catch (e) {
    pdfTestBanner.value = {
      tone: 'error',
      text: (e as Error).message || '测试 PDF 识别接口失败',
    }
  } finally {
    pdfTesting.value = false
  }
}

const aiSaveState = ref<'idle' | 'saving' | 'saved' | 'error'>('idle')
const aiSaveMessage = ref('')
const aiTestBanner = ref<{ tone: 'ok' | 'error'; text: string } | null>(null)
const aiTesting = ref(false)
const DEFAULT_OLLAMA_URL = 'http://127.0.0.1:11434'

async function autoSaveAi() {
  aiSaveState.value = 'saving'
  aiSaveMessage.value = ''
  try {
    const saved = await answersApi.saveSettings({
      provider: aiForm.value.provider,
      base_url: aiForm.value.base_url,
      model: aiForm.value.model,
      timeout: aiForm.value.timeout,
      has_key: aiForm.value.has_key,
      api_key: aiForm.value.api_key || undefined,
      clear_key: false,
    })
    aiForm.value = { ...saved, api_key: '', clear_key: false }
    aiSaveState.value = 'saved'
    aiSaveMessage.value = '已自动保存'
  } catch (e) {
    aiSaveState.value = 'error'
    aiSaveMessage.value = (e as Error).message
  }
}

function selectAiProvider(nextProvider: 'ollama' | 'compatible') {
  if (aiForm.value.provider === nextProvider) return
  aiForm.value.provider = nextProvider
  aiTestBanner.value = null
  if (nextProvider === 'ollama') {
    const cur = aiForm.value.base_url.trim()
    if (!cur || (!cur.includes('127.0.0.1') && !cur.includes('localhost'))) {
      aiForm.value.base_url = DEFAULT_OLLAMA_URL
    }
  }
  void autoSaveAi()
}

function resetOllamaDefaultUrl() {
  aiForm.value.base_url = DEFAULT_OLLAMA_URL
  aiTestBanner.value = null
  void autoSaveAi()
}

async function testAi() {
  if (aiTesting.value) return
  aiTesting.value = true
  aiTestBanner.value = null
  try {
    await autoSaveAi()
    const res = await answersApi.testSettings()
    aiTestBanner.value = {
      tone: res.connected ? 'ok' : 'error',
      text: res.message || (res.connected ? '模型连接测试通过' : '模型连接测试异常'),
    }
  } catch (e) {
    aiTestBanner.value = {
      tone: 'error',
      text: (e as Error).message || '测试模型连接失败',
    }
  } finally {
    aiTesting.value = false
  }
}

function buildSpeechPayload(kind: 'tts' | 'asr') {
  const f = kind === 'tts' ? ttsForm.value : asrForm.value
  const base = {
    provider: f.provider,
    base_url: f.base_url,
    model: f.model,
    device: f.device,
    dtype: f.dtype,
    timeout: f.timeout,
    api_key: f.api_key || undefined,
    clear_key: f.clear_key,
    launch_mode: f.launch_mode,
    python_path: f.python_path,
    model_path: f.model_path,
    custom_command: f.custom_command,
  }
  return kind === 'tts'
    ? {
        ...base,
        word_mode: f.word_mode || 'windows_sapi',
        sentence_mode: f.sentence_mode || 'local',
        windows_voice: f.windows_voice || '',
        active_local_model_id: f.active_local_model_id || 'builtin-kokoro',
        local_models: f.local_models || [],
        voice: f.voice || 'bf_emma',
        speed: f.speed ?? 0.9,
      }
    : {
        ...base,
        mode: f.mode || 'local',
        active_local_model_id: f.active_local_model_id || 'builtin-qwen3-asr',
        local_models: f.local_models || [],
      }
}

async function autoSaveSpeechModel(kind: 'tts' | 'asr') {
  speechSaveState.value[kind] = 'saving'
  speechSaveMessage.value[kind] = ''
  try {
    const saved = await speaklabApi.saveModelsConfig({ [kind]: buildSpeechPayload(kind) })
    applySpeechModels(saved)
    await refreshSpeechStatus()
    speechSaveState.value[kind] = 'saved'
    speechSaveMessage.value[kind] = '已自动保存'
  } catch (e) {
    speechSaveState.value[kind] = 'error'
    speechSaveMessage.value[kind] = (e as Error).message
  }
}

async function testSpeechModel(kind: 'tts' | 'asr') {
  busy.value = true
  const short = kind === 'tts' ? 'TTS' : 'STT'
  try {
    const saved = await speaklabApi.saveModelsConfig({ [kind]: buildSpeechPayload(kind) })
    applySpeechModels(saved)
    const res = await speaklabApi.testModels()
    await refreshSpeechStatus()
    const info = res[kind]
    const fallbackHint =
      kind === 'tts'
        ? 'TTS 服务不可达，口语跟读将自动降级为浏览器语音朗读'
        : 'STT 服务不可达，口语跟读将回退前端文本对照评分'
    const msg = info.ok
      ? `模型 ${info.model || (kind === 'tts' ? ttsForm.value.model : asrForm.value.model)} 连通正常（延迟 ${info.latency_ms ?? '--'} ms）`
      : info.detail || fallbackHint
    await showPopup(info.ok ? 'success' : 'warn', info.ok ? `${short} 接口连通性正常` : `${short} 接口连接异常`, msg)
  } catch (e) {
    await showPopup('error', `测试 ${short} 接口失败`, (e as Error).message)
  } finally {
    busy.value = false
  }
}

async function startSpeechModel(kind: 'tts' | 'asr') {
  speechActionBusy.value[kind] = true
  const short = kind === 'tts' ? 'TTS' : 'STT'
  try {
    const saved = await speaklabApi.saveModelsConfig({ [kind]: buildSpeechPayload(kind) })
    applySpeechModels(saved)
    const st = await speaklabApi.startLocalModel(kind)
    if (speechStatus.value) {
      speechStatus.value = { ...speechStatus.value, [kind]: st }
    } else {
      await refreshSpeechStatus()
    }
    scheduleStatusPoll()
    if (st.already_running && st.state === 'running') {
      await showPopup('info', `${short} 本地服务已在运行`, `服务已监听 ${st.base_url}，无需重复启动。`)
    }
  } catch (e) {
    await showPopup('error', `启动 ${short} 本地模型失败`, (e as Error).message)
  } finally {
    speechActionBusy.value[kind] = false
  }
}

async function stopSpeechModel(kind: 'tts' | 'asr') {
  speechActionBusy.value[kind] = true
  const short = kind === 'tts' ? 'TTS' : 'STT'
  try {
    const res = await speaklabApi.stopLocalModel(kind)
    if (speechStatus.value) {
      speechStatus.value = { ...speechStatus.value, [kind]: res.status }
    } else {
      await refreshSpeechStatus()
    }
    await showPopup('success', `已停止 ${short} 本地模型`, '托管本地推理进程已终止。')
  } catch (e) {
    await showPopup('error', `停止 ${short} 本地模型失败`, (e as Error).message)
  } finally {
    speechActionBusy.value[kind] = false
  }
}

onMounted(() => {
  activeMonitor = true
  window.addEventListener('message', onAuthWindowMessage)
  void loadAll()
})
onActivated(() => {
  activeMonitor = true
  void loadAll()
})
onDeactivated(() => {
  activeMonitor = false
  clearStatusPoll()
})
onBeforeUnmount(() => {
  activeMonitor = false
  window.removeEventListener('message', onAuthWindowMessage)
  clearStatusPoll()
})
</script>

<template>
  <section class="community-page">
    <div class="community-header">
      <div>
        <h1>设置与本地媒体管理</h1>
        <p>配置官方大版本同步通道、匿名统计隐私开关、答案大模型、口语 TTS / STT 模型接口，以及大文件 PDF / 音频本地挂载。</p>
      </div>
    </div>

    <!-- Top-row Media Coverage KPIs -->
    <div v-if="mediaSum" class="comm-grid-4" style="margin-bottom:14px">
      <div class="comm-kpi"><div class="comm-kpi-label">原卷 PDF 覆盖</div><div class="comm-kpi-value">{{ mediaSum.coverage.exam_pdf }} / {{ mediaSum.total_exams }}</div></div>
      <div class="comm-kpi"><div class="comm-kpi-label">答案 PDF 覆盖</div><div class="comm-kpi-value">{{ mediaSum.coverage.answer_pdf }} / {{ mediaSum.total_exams }}</div></div>
      <div class="comm-kpi"><div class="comm-kpi-label">听力音频覆盖</div><div class="comm-kpi-value">{{ mediaSum.coverage.audio }} / {{ mediaSum.total_exams }}</div></div>
      <div class="comm-kpi">
        <div class="comm-kpi-label">官方同步 / 本地覆盖占用</div>
        <div class="comm-kpi-value" style="font-size:15px">{{ fmtBytes(mediaSum.disk_bytes.official_media) }}</div>
        <div class="small muted">本地覆盖：{{ fmtBytes(mediaSum.disk_bytes.local_media) }}</div>
      </div>
    </div>

    <!-- Software Version & Incremental Hot-Update Card -->
    <AppUpdateCard
      :status="appUpdateStatus"
      :check-result="appUpdateCheck"
      :busy="busy"
      :checking="appUpdateChecking"
      :applying="appUpdateApplying"
      :rolling-back="appUpdateRollingBack"
      :save-state="appUpdateSaveState"
      :save-message="appUpdateSaveMessage"
      :banner="appUpdateBanner"
      @save-base-url="saveAppUpdateGateway"
      @check="checkAppUpdate"
      @apply="applyAppUpdate"
      @rollback="rollbackAppUpdate"
    />

    <div class="comm-grid-2">
      <!-- Sync & Telemetry -->
      <div v-if="syncForm" class="comm-card sync-channel-card">
        <div class="sl-ai-head">
          <div>
            <h2>同步通道与匿名统计</h2>
            <p class="small muted" style="margin:4px 0 0">
              本机匿名客户端 ID：<code>{{ syncForm.client_id }}</code>（纯随机 UUID，不含任何个人或路径信息）
            </p>
          </div>
          <span class="sl-ai-save-pill" :class="syncForm.mode === 'remote_http' ? 'saved' : 'neutral'">
            {{ syncForm.mode === 'remote_http' ? '云端分发' : syncForm.mode === 'local_dir' ? '本地目录' : '本地服务' }}
          </span>
        </div>

        <div class="comm-form-row">
          <label for="sync-mode-select">传输模式</label>
          <select
            v-if="syncForm.local_sync_available"
            id="sync-mode-select"
            v-model="syncForm.mode"
            class="comm-input"
            @change="onSyncModeChange"
          >
            <option value="remote_http">云端开源分发（GitHub 私有库网关）</option>
            <option value="local_dir">本地目录直连（同机管理端）</option>
            <option value="local_http">本地管理端服务（HTTP 127.0.0.1:8766）</option>
          </select>
          <input id="sync-mode-select" v-else class="comm-input" value="云端开源分发（GitHub 私有库网关）" readonly />
        </div>

        <template v-if="syncForm.mode === 'remote_http' || !syncForm.local_sync_available">
          <div class="comm-form-row">
            <label for="sync-release-url">远端发布清单基址 URL（Cloudflare Worker 地址）</label>
            <input id="sync-release-url" v-model="syncForm.release_base_url" class="comm-input" placeholder="https://api.2270164.xyz" />
          </div>
          <div class="comm-form-row">
            <label for="sync-inbox-url">远端上行中转接口 URL（可选）</label>
            <input id="sync-inbox-url" v-model="syncForm.inbox_api_url" class="comm-input" placeholder="https://api.2270164.xyz/inbox" />
          </div>
        </template>

        <template v-else-if="syncForm.mode === 'local_dir'">
          <div class="comm-form-row">
            <label for="sync-releases-dir">本地发布目录（releases_dir）</label>
            <input id="sync-releases-dir" v-model="syncForm.releases_dir" class="comm-input" placeholder="../四六级试卷管理系统/data/releases/current" />
          </div>
          <div class="comm-form-row">
            <label for="sync-inbox-dir">本地收件箱目录（inbox_dir）</label>
            <input id="sync-inbox-dir" v-model="syncForm.inbox_dir" class="comm-input" placeholder="../四六级试卷管理系统/data/remote_inbox" />
          </div>
        </template>

        <template v-else-if="syncForm.mode === 'local_http'">
          <div class="comm-form-row">
            <label for="sync-admin-url">本地管理端服务地址（admin_base_url）</label>
            <input id="sync-admin-url" v-model="syncForm.admin_base_url" class="comm-input" placeholder="http://127.0.0.1:8766" />
          </div>
        </template>

        <div class="comm-form-row">
          <label class="comm-check-label"><input v-model="syncForm.auto_check_on_startup" type="checkbox" />启动工作台时后台静默检查官方更新</label>
          <label class="comm-check-label"><input v-model="syncForm.telemetry_enabled" type="checkbox" />允许上报轻量匿名使用事件（仅 5 类：心跳/浏览/导出/查更/补丁应用）</label>
        </div>

        <div class="sync-actions-bar">
          <button
            v-if="syncForm.mode === 'remote_http' || !syncForm.local_sync_available"
            type="button"
            class="secondary-button"
            :disabled="busy || (syncForm.release_base_url.trim() === DEFAULT_REMOTE_RELEASE_URL && syncForm.inbox_api_url.trim() === DEFAULT_REMOTE_INBOX_URL)"
            title="恢复两个远端仓库网关的默认 URL"
            @click="resetRemoteSyncUrls"
          >
            恢复默认
          </button>
          <div class="sync-actions-right">
            <button type="button" class="secondary-button" :disabled="busy" @click="testSync"><Icon name="sync" />测试通道连通性</button>
            <button type="button" class="primary-button" :disabled="busy" @click="saveSync"><Icon name="check" />保存同步设置</button>
          </div>
        </div>
      </div>

      <!-- Standalone GitHub Star Auth & Access Key Card -->
      <div class="comm-card gh-auth-card">
        <div class="sl-ai-head">
          <div>
            <h2>GitHub 点赞授权与访问密钥</h2>
            <p class="small muted" style="margin:4px 0 0">通过 GitHub Star 验证获取 30 天访问密钥，或手动粘贴管理端签发的永久密钥。</p>
          </div>
          <span
            class="sl-ai-save-pill"
            :class="!remoteAuth?.has_access_key ? 'neutral' : remoteAuth.expired ? 'error' : 'saved'"
          >
            {{
              !remoteAuth?.has_access_key
                ? '未授权'
                : remoteAuth.expired
                  ? '已过期'
                  : remoteAuth.permanent
                    ? '永久密钥'
                    : remoteAuth.days_left
                      ? `剩余 ${remoteAuth.days_left} 天`
                      : '已授权'
            }}
          </span>
        </div>

        <div class="comm-form-row" style="margin-bottom:14px">
          <label for="manual-access-key">访问密钥</label>
          <div class="gh-manual-row">
            <input
              id="manual-access-key"
              v-model="manualAccessKey"
              class="comm-input"
              placeholder="粘贴访问密钥（etc46.v1.... / etc46.adm.v1....）"
            />
            <button type="button" class="secondary-button" :disabled="busy || !manualAccessKey.trim()" @click="saveManualAccessKey">保存密钥</button>
          </div>
        </div>

        <GithubAuthArt
          :activated="Boolean(remoteAuth?.has_access_key)"
          :expired="Boolean(remoteAuth?.expired)"
        />

        <div v-if="remoteAuth?.has_access_key" class="gh-auth-status-box">
          <div class="gh-auth-status-row">
            <span class="gh-auth-label">授权状态</span>
            <strong :class="remoteAuth.expired ? 'gh-text-danger' : 'gh-text-ok'">
              {{
                remoteAuth.expired
                  ? '已过期，请重新验证'
                  : remoteAuth.permanent
                    ? '已授权（永久有效）'
                    : '已授权（30 天有效）'
              }}
            </strong>
          </div>
          <div v-if="remoteAuth.github_login" class="gh-auth-status-row">
            <span class="gh-auth-label">{{ remoteAuth.permanent ? '密钥来源' : 'GitHub 账号' }}</span>
            <code>{{ remoteAuth.github_login }}</code>
          </div>
          <div v-if="remoteAuth.access_key_masked" class="gh-auth-status-row">
            <span class="gh-auth-label">当前密钥</span>
            <code>{{ remoteAuth.access_key_masked }}</code>
          </div>
        </div>

        <div class="gh-auth-actions-right">
          <button v-if="remoteAuth?.has_access_key" type="button" class="secondary-button" :disabled="busy" @click="refreshRemoteAuth(true)">校验密钥</button>
          <button v-if="remoteAuth?.has_access_key" type="button" class="secondary-button" :disabled="busy" @click="clearRemoteAccessKey">清除密钥</button>
          <button type="button" class="primary-button" :disabled="busy" @click="startGithubStarAuth">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <path d="M12 .5C5.65.5.5 5.65.5 12c0 5.08 3.29 9.39 7.86 10.91.58.11.79-.25.79-.56 0-.28-.01-1.02-.02-2-3.2.7-3.88-1.54-3.88-1.54-.52-1.33-1.28-1.68-1.28-1.68-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.77 2.71 1.26 3.37.96.1-.75.4-1.26.73-1.55-2.55-.29-5.24-1.28-5.24-5.69 0-1.26.45-2.29 1.19-3.1-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.18 1.18a11.1 11.1 0 0 1 5.78 0c2.2-1.49 3.17-1.18 3.17-1.18.63 1.59.23 2.76.11 3.05.74.81 1.19 1.84 1.19 3.1 0 4.42-2.69 5.39-5.26 5.68.41.36.78 1.06.78 2.14 0 1.54-.01 2.78-.01 3.16 0 .31.21.68.8.56A11.51 11.51 0 0 0 23.5 12C23.5 5.65 18.35.5 12 .5Z" />
            </svg>
            前往 GitHub 点赞获取密钥
          </button>
        </div>
      </div>
    </div>

    <!-- Row 2: PDF Recognition Models (left) + Personal AI Model (right) -->
    <div class="comm-grid-2">
      <PdfModelCard
        :form="pdfForm"
        :status="pdfModels"
        :busy="busy"
        :detecting="pdfDetecting"
        :testing="pdfTesting"
        :save-state="pdfSaveState"
        :save-message="pdfSaveMessage"
        :test-banner="pdfTestBanner"
        @auto-save="autoSavePdfModels"
        @detect="detectPdfModels"
        @test="testPdfModelApi"
        @clear-banner="pdfTestBanner = null"
      />

      <!-- Personal AI Model Settings -->
      <div class="comm-card sl-ai-card">
        <div class="sl-ai-head">
          <div>
            <h2>个人答案生成大模型（独立配置）</h2>
            <p class="small muted" style="margin:4px 0 0">官方随包发布的答案无需配置密钥即可直接查阅；切换模式或修改参数后自动保存。</p>
          </div>
          <span v-if="aiSaveState !== 'idle'" class="sl-ai-save-pill" :class="aiSaveState">
            {{ aiSaveState === 'saving' ? '正在保存…' : aiSaveState === 'error' ? aiSaveMessage || '保存失败' : aiSaveMessage || '已自动保存' }}
          </span>
        </div>

        <div class="sl-ai-slider" role="radiogroup" aria-label="个人大模型运行方式">
          <div
            class="sl-ai-thumb"
            :style="{
              width: 'calc((100% - 8px) / 2)',
              transform: `translateX(${aiForm.provider === 'ollama' ? 0 : 100}%)`,
            }"
            aria-hidden="true"
          />
          <button
            type="button"
            role="radio"
            class="sl-ai-opt"
            :class="{ active: aiForm.provider === 'ollama' }"
            :aria-checked="aiForm.provider === 'ollama'"
            @click="selectAiProvider('ollama')"
          >
            本地 Ollama
          </button>
          <button
            type="button"
            role="radio"
            class="sl-ai-opt"
            :class="{ active: aiForm.provider === 'compatible' }"
            :aria-checked="aiForm.provider === 'compatible'"
            @click="selectAiProvider('compatible')"
          >
            API 接口
          </button>
        </div>

        <div v-if="aiTestBanner" class="sl-ai-test-banner" :class="aiTestBanner.tone">
          {{ aiTestBanner.text }}
        </div>

        <Transition name="sl-ai-swap" mode="out-in">
          <div v-if="aiForm.provider === 'ollama'" key="ollama" class="sl-ai-panel">
            <div class="comm-grid-2">
              <div class="comm-form-row">
                <label>本地 Ollama 地址（Base URL）</label>
                <div class="sl-ai-url-row">
                  <input
                    v-model="aiForm.base_url"
                    class="comm-input"
                    placeholder="http://127.0.0.1:11434"
                    @change="autoSaveAi"
                  />
                  <button
                    type="button"
                    class="sl-ai-reset-btn"
                    title="还原默认 Ollama 地址 http://127.0.0.1:11434"
                    :disabled="aiForm.base_url.trim() === DEFAULT_OLLAMA_URL"
                    @click="resetOllamaDefaultUrl"
                  >
                    还原默认
                  </button>
                </div>
              </div>
              <div class="comm-form-row">
                <label>超时时间（秒）</label>
                <input
                  v-model.number="aiForm.timeout"
                  type="number"
                  min="15"
                  max="600"
                  class="comm-input"
                  @change="autoSaveAi"
                />
              </div>
            </div>
            <div class="comm-form-row">
              <label>模型名称</label>
              <input
                v-model="aiForm.model"
                class="comm-input"
                placeholder="如：qwen2.5:14b"
                @change="autoSaveAi"
              />
            </div>
            <div class="sl-ai-actions-right">
              <button class="secondary-button" :disabled="busy || aiTesting" @click="testAi">
                {{ aiTesting ? '测试中…' : '测试 Ollama 连通性' }}
              </button>
            </div>
          </div>

          <div v-else key="compatible" class="sl-ai-panel">
            <div class="comm-grid-2">
              <div class="comm-form-row">
                <label>服务地址（Base URL）</label>
                <input
                  v-model="aiForm.base_url"
                  class="comm-input"
                  placeholder="https://api.openai.com/v1"
                  @change="autoSaveAi"
                />
              </div>
              <div class="comm-form-row">
                <label>超时时间（秒）</label>
                <input
                  v-model.number="aiForm.timeout"
                  type="number"
                  min="15"
                  max="600"
                  class="comm-input"
                  @change="autoSaveAi"
                />
              </div>
            </div>
            <div class="comm-grid-2">
              <div class="comm-form-row">
                <label>模型名称</label>
                <input
                  v-model="aiForm.model"
                  class="comm-input"
                  placeholder="如：gpt-4o-mini / deepseek-chat"
                  @change="autoSaveAi"
                />
              </div>
              <div class="comm-form-row">
                <label>API Key（{{ aiForm.has_key ? '已保存密钥，留空不变' : '当前未保存' }}）</label>
                <input
                  v-model="aiForm.api_key"
                  type="password"
                  class="comm-input"
                  placeholder="输入密钥后自动保存"
                  @change="autoSaveAi"
                />
              </div>
            </div>
            <div class="sl-ai-actions-right">
              <button class="secondary-button" :disabled="busy || aiTesting" @click="testAi">
                {{ aiTesting ? '测试中…' : '测试 API 接口连通性' }}
              </button>
            </div>
          </div>
        </Transition>
      </div>
    </div>

    <!-- SpeakLab Speech Models (TTS & STT/ASR) -->
    <div class="comm-grid-2">
      <SpeechModelCard
        kind="tts"
        title="口语跟读 · 文字转语音（TTS）"
        description="分别设置单词与句子的音频生成方式，切换即自动保存。"
        :form="ttsForm"
        :runtime-status="speechStatus?.tts ?? null"
        :busy="busy"
        :action-busy="speechActionBusy.tts"
        :save-state="speechSaveState.tts"
        :save-message="speechSaveMessage.tts"
        @auto-save="autoSaveSpeechModel('tts')"
        @test="testSpeechModel('tts')"
        @start="startSpeechModel('tts')"
        @stop="stopSpeechModel('tts')"
        @refresh-status="refreshSpeechStatus"
      />
      <SpeechModelCard
        kind="asr"
        title="口语跟读 · 语音转文字（STT / ASR）"
        description="选择跟读评分识别模型的运行方式，切换即自动保存。"
        :form="asrForm"
        :runtime-status="speechStatus?.asr ?? null"
        :busy="busy"
        :action-busy="speechActionBusy.asr"
        :save-state="speechSaveState.asr"
        :save-message="speechSaveMessage.asr"
        @auto-save="autoSaveSpeechModel('asr')"
        @test="testSpeechModel('asr')"
        @start="startSpeechModel('asr')"
        @stop="stopSpeechModel('asr')"
        @refresh-status="refreshSpeechStatus"
      />
    </div>
  </section>
</template>

<style scoped>
.sl-ai-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.sl-ai-head h2 {
  margin: 0;
}
.sl-ai-save-pill {
  flex-shrink: 0;
  font-size: 11.5px;
  font-weight: 600;
  padding: 3px 10px;
  border-radius: 999px;
  border: 1px solid transparent;
}
.sl-ai-save-pill.saving {
  background: #fdf3df;
  color: #965b12;
  border-color: #edd29d;
}
.sl-ai-save-pill.saved {
  background: #e6f4ea;
  color: #1c5b43;
  border-color: #bfe0c9;
}
.sl-ai-save-pill.error {
  background: #fdecec;
  color: #a12c2c;
  border-color: #f2c0c0;
}
.sl-ai-save-pill.neutral {
  background: #f1f5f9;
  color: #475569;
  border-color: #cbd5e1;
}
.comm-check-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 500;
  cursor: pointer;
}
.sync-channel-card {
  display: flex;
  flex-direction: column;
}
.sync-actions-bar {
  margin-top: auto;
  padding-top: 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}
.sync-actions-right {
  margin-left: auto;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.gh-auth-card {
  display: flex;
  flex-direction: column;
}
.gh-auth-actions-right {
  margin-top: auto;
  padding-top: 8px;
  display: flex;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
}
.gh-auth-status-box {
  margin-bottom: 14px;
  padding: 12px 14px;
  border-radius: 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.gh-auth-status-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
}
.gh-auth-label {
  color: var(--muted);
  flex-shrink: 0;
}
.gh-text-ok {
  color: #1c5b43;
}
.gh-text-danger {
  color: #a12c2c;
}
.gh-manual-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.gh-manual-row .comm-input {
  flex: 1;
  min-width: 0;
}
.sl-ai-slider {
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
.sl-ai-thumb {
  position: absolute;
  top: 4px;
  bottom: 4px;
  left: 4px;
  border-radius: 9px;
  background: #ffffff;
  box-shadow: 0 2px 6px rgba(20, 50, 40, 0.1), 0 0 0 1px rgba(35, 91, 75, 0.08);
  transition: transform 280ms cubic-bezier(0.16, 1, 0.3, 1);
  pointer-events: none;
}
.sl-ai-opt {
  position: relative;
  z-index: 1;
  flex: 1;
  height: 32px;
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  border-radius: 8px;
  transition: color 180ms ease;
}
.sl-ai-opt.active {
  color: var(--green);
}
.sl-ai-test-banner {
  margin-bottom: 10px;
  padding: 7px 11px;
  border-radius: 8px;
  font-size: 12px;
  font-weight: 500;
}
.sl-ai-test-banner.ok {
  background: #e6f4ea;
  color: #1c5b43;
  border: 1px solid #bfe0c9;
}
.sl-ai-test-banner.error {
  background: #fdecec;
  color: #a12c2c;
  border: 1px solid #f2c0c0;
}
.sl-ai-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sl-ai-url-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.sl-ai-url-row .comm-input {
  flex: 1;
  min-width: 0;
}
.sl-ai-reset-btn {
  flex-shrink: 0;
  height: 36px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid #d1dcc8;
  background: #ffffff;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.sl-ai-reset-btn:hover:not(:disabled) {
  background: #e9f2e4;
  border-color: #b4c8ab;
  color: var(--green);
}
.sl-ai-reset-btn:disabled {
  opacity: 0.5;
  cursor: default;
}
.sl-ai-actions-right {
  display: flex;
  justify-content: flex-end;
  margin-top: 4px;
}
.sl-ai-swap-enter-active {
  transition: opacity 200ms ease, transform 220ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-ai-swap-leave-active {
  transition: opacity 130ms ease;
}
.sl-ai-swap-enter-from {
  opacity: 0;
  transform: translateY(4px);
}
.sl-ai-swap-leave-to {
  opacity: 0;
}
@media (prefers-reduced-motion: reduce) {
  .sl-ai-thumb,
  .sl-ai-swap-enter-active,
  .sl-ai-swap-leave-active {
    transition: none;
  }
}
</style>

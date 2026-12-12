<script setup lang="ts">
import { computed } from 'vue'
import type {
  PdfLocalEngine,
  PdfModelEngineStatus,
  PdfModelRunMode,
  PdfModelsStatus,
} from '../../../../api/community-types'

export interface PdfModelFormState {
  mode: PdfModelRunMode
  local_engine: PdfLocalEngine
  python_executable: string
  base_url: string
  model: string
  timeout: number
  has_key: boolean
  api_key: string
  clear_key: boolean
}

const props = defineProps<{
  form: PdfModelFormState
  status: PdfModelsStatus | null
  busy: boolean
  detecting: boolean
  testing: boolean
  saveState?: 'idle' | 'saving' | 'saved' | 'error'
  saveMessage?: string
  testBanner?: { tone: 'ok' | 'error' | 'info'; text: string } | null
}>()

const emit = defineEmits<{
  autoSave: []
  detect: []
  test: []
  clearBanner: []
}>()

const MODE_OPTIONS: Array<{ value: PdfModelRunMode; label: string }> = [
  { value: 'builtin', label: '内置轻量' },
  { value: 'local', label: '本地模型' },
  { value: 'remote_api', label: 'API 接口' },
]

const LOCAL_ENGINES: Array<{ id: PdfLocalEngine; name: string; tag: string; desc: string }> = [
  { id: 'mineru', name: 'MinerU', tag: '推荐', desc: '版面结构化与深度 OCR 提取（mineru / magic-pdf）' },
  { id: 'marker', name: 'Marker', tag: '高精度', desc: '高精度 PDF 版面解析（marker-pdf）' },
]

const activeModeIndex = computed(() => {
  const idx = MODE_OPTIONS.findIndex((o) => o.value === props.form.mode)
  return idx >= 0 ? idx : 0
})

const sliderThumbStyle = computed(() => ({
  width: `calc((100% - 8px) / ${MODE_OPTIONS.length})`,
  transform: `translateX(${activeModeIndex.value * 100}%)`,
}))

const activeLocalMeta = computed(
  () => LOCAL_ENGINES.find((e) => e.id === props.form.local_engine) ?? LOCAL_ENGINES[0],
)

const activeLocalStatus = computed<PdfModelEngineStatus | null>(() => {
  if (!props.status) return null
  return props.form.local_engine === 'marker' ? props.status.marker : props.status.mineru
})

const localMonitorTone = computed(() => {
  if (props.detecting) return 'amber'
  if (!activeLocalStatus.value) return 'neutral'
  return activeLocalStatus.value.available ? 'green' : 'red'
})

const localMonitorLabel = computed(() => {
  if (props.detecting) return '正在检测环境…'
  if (!activeLocalStatus.value) return '待检测'
  if (activeLocalStatus.value.available) {
    const ver = activeLocalStatus.value.version ? ` (${activeLocalStatus.value.version})` : ''
    return `已就绪${ver}`
  }
  return '未检测到'
})

function selectMode(nextMode: PdfModelRunMode) {
  if (props.form.mode === nextMode) return
  props.form.mode = nextMode
  emit('clearBanner')
  emit('autoSave')
}

function selectLocalEngine(engine: PdfLocalEngine) {
  if (props.form.local_engine === engine) return
  props.form.local_engine = engine
  emit('clearBanner')
  emit('autoSave')
}

function emitAutoSave() {
  emit('autoSave')
}
</script>

<template>
  <div class="comm-card sl-model-card">
    <div class="sl-card-head">
      <div>
        <h2>PDF 识别与版面解析模型</h2>
        <p class="small muted" style="margin:4px 0 0">默认使用内置 RapidOCR；有条件的用户可切换本地 MinerU / Marker 或接入远程 API，切换即自动保存。</p>
      </div>
      <span v-if="saveState && saveState !== 'idle'" class="sl-save-pill" :class="saveState">
        {{ saveState === 'saving' ? '正在保存…' : saveState === 'error' ? saveMessage || '保存失败' : saveMessage || '已自动保存' }}
      </span>
    </div>

    <!-- Sliding Segmented Mode Selector -->
    <div class="sl-mode-slider" role="radiogroup" aria-label="PDF 识别模型运行方式">
      <div class="sl-mode-thumb" :style="sliderThumbStyle" aria-hidden="true" />
      <button
        v-for="opt in MODE_OPTIONS"
        :key="opt.value"
        type="button"
        role="radio"
        class="sl-mode-opt"
        :class="{ active: form.mode === opt.value }"
        :aria-checked="form.mode === opt.value"
        @click="selectMode(opt.value)"
      >
        {{ opt.label }}
      </button>
    </div>

    <div v-if="testBanner" class="sl-test-banner" :class="testBanner.tone">
      {{ testBanner.text }}
    </div>

    <Transition name="sl-panel-swap" mode="out-in">
      <!-- 1. Built-in RapidOCR -->
      <div v-if="form.mode === 'builtin'" key="builtin" class="sl-mode-panel">
        <div class="sl-info-box">
          <div class="sl-info-main">
            <div class="sl-pdf-title-row">
              <strong>内置 RapidOCR + PyMuPDF</strong>
              <span class="sl-save-pill" :class="status?.rapidocr.available ? 'saved' : 'error'">
                {{ status?.rapidocr.available ? `已就绪${status.rapidocr.version ? ` v${status.rapidocr.version}` : ''}` : '未安装' }}
              </span>
            </div>
            <p class="small muted">
              {{ status?.rapidocr.message || '无需配置大模型、零显存占用，纯 CPU 毫秒级完成区域文字与公式 OCR。' }}
            </p>
          </div>
          <button
            type="button"
            class="sl-mini-tool"
            :disabled="busy || detecting"
            @click="$emit('detect')"
          >
            {{ detecting ? '检测中…' : '重新检测' }}
          </button>
        </div>

        <div class="sl-pdf-footnote">
          <span>适用场景：局部框选纠错、常规真题文字与公式识别。如需整卷高精度版面解析，可切换「本地模型」或「API 接口」。</span>
        </div>
      </div>

      <!-- 2. Local Engine (MinerU / Marker via external Python env) -->
      <div v-else-if="form.mode === 'local'" key="local" class="sl-mode-panel">
        <div class="sl-local-list-bar">
          <div class="sl-local-pills">
            <button
              v-for="eng in LOCAL_ENGINES"
              :key="eng.id"
              type="button"
              class="sl-local-pill"
              :class="{ active: form.local_engine === eng.id }"
              @click="selectLocalEngine(eng.id)"
            >
              <span>{{ eng.name }}</span>
              <span class="sl-local-kind">{{ eng.tag }}</span>
            </button>
          </div>
          <button
            type="button"
            class="sl-mini-tool"
            :disabled="busy || detecting"
            @click="$emit('detect')"
          >
            {{ detecting ? '检测中…' : '重新检测' }}
          </button>
        </div>

        <div class="comm-form-row">
          <label for="pdf-python-input">Python 环境路径（留空默认使用当前环境）</label>
          <input
            id="pdf-python-input"
            v-model="form.python_executable"
            class="comm-input"
            placeholder="如：D:\conda\envs\mineru\python.exe 或 /opt/mineru/bin/python"
            @change="emitAutoSave"
          />
        </div>

        <div class="sl-monitor-box" :class="localMonitorTone">
          <div class="sl-monitor-head">
            <div class="sl-monitor-identity">
              <span class="sl-state-pill" :class="localMonitorTone">
                <span class="sl-state-dot" :class="[localMonitorTone, { pulse: detecting }]" />
                <span>{{ activeLocalMeta.name }} · {{ localMonitorLabel }}</span>
              </span>
            </div>
            <span class="sl-source-chip">{{ activeLocalMeta.desc }}</span>
          </div>

          <div
            class="sl-monitor-hint"
            :class="{ error: activeLocalStatus && !activeLocalStatus.available }"
          >
            {{ activeLocalStatus?.message || `正在检测 ${activeLocalMeta.name} 运行环境…` }}
          </div>

          <div v-if="status?.resolved_python" class="sl-monitor-footer">
            <span class="sl-monitor-summary" :title="status.resolved_python">
              检测解释器：<code>{{ status.resolved_python }}</code>
            </span>
          </div>
        </div>
      </div>

      <!-- 3. Remote / External HTTP API -->
      <div v-else key="remote_api" class="sl-mode-panel">
        <div class="comm-grid-2">
          <div class="comm-form-row">
            <label>服务地址（Base URL）</label>
            <input
              v-model="form.base_url"
              class="comm-input"
              placeholder="如：https://mineru.net/api/v4 或 http://127.0.0.1:8790"
              @change="emitAutoSave"
            />
          </div>
          <div class="comm-form-row">
            <label>超时时间（秒）</label>
            <input
              v-model.number="form.timeout"
              type="number"
              min="10"
              max="600"
              class="comm-input"
              @change="emitAutoSave"
            />
          </div>
        </div>

        <div class="comm-grid-2">
          <div class="comm-form-row">
            <label>解析引擎 / 模型名称</label>
            <input
              v-model="form.model"
              class="comm-input"
              placeholder="如：mineru / marker"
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

        <div class="sl-panel-actions-right">
          <button
            type="button"
            class="secondary-button"
            :disabled="busy || testing"
            @click="$emit('test')"
          >
            {{ testing ? '测试中…' : '测试 PDF 识别接口连通性' }}
          </button>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.sl-model-card {
  display: flex;
  flex-direction: column;
}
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
  transition: transform 280ms cubic-bezier(0.16, 1, 0.3, 1);
  pointer-events: none;
}
.sl-mode-opt {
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
.sl-mode-opt.active {
  color: var(--green);
}

.sl-test-banner {
  margin-bottom: 10px;
  padding: 7px 11px;
  border-radius: 8px;
  font-size: 12px;
  font-weight: 500;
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
.sl-test-banner.info {
  background: #eef6ff;
  color: #1e4d8c;
  border: 1px solid #c5dcf8;
}

.sl-mode-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.sl-info-box {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border-radius: 10px;
  background: #f5f9f2;
  border: 1px solid #d5e4cf;
}
.sl-info-main {
  flex: 1;
  min-width: 0;
}
.sl-pdf-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 4px;
}
.sl-info-main strong {
  font-size: 13.5px;
  color: var(--green);
}
.sl-info-main p {
  margin: 0;
  line-height: 1.5;
}
.sl-pdf-footnote {
  padding: 9px 12px;
  border-radius: 9px;
  background: #f8faf7;
  border: 1px dashed #d5e0cf;
  font-size: 12px;
  color: var(--muted);
  line-height: 1.55;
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
  flex-wrap: wrap;
  gap: 6px;
}
.sl-local-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid #d4dfd0;
  background: #f8faf7;
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease, color 140ms ease;
}
.sl-local-pill.active {
  background: #e6f3ea;
  border-color: #8cc09e;
  color: var(--green);
}
.sl-local-kind {
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 999px;
  background: rgba(35, 91, 75, 0.1);
  color: var(--green);
}

.sl-mini-tool {
  flex-shrink: 0;
  height: 30px;
  padding: 0 11px;
  border-radius: 8px;
  border: 1px solid #d1dcc8;
  background: #ffffff;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.sl-mini-tool:hover:not(:disabled) {
  background: #e9f2e4;
  border-color: #b4c8ab;
  color: var(--green);
}
.sl-mini-tool:disabled {
  opacity: 0.55;
  cursor: default;
}

.sl-monitor-box {
  padding: 11px 13px;
  border-radius: 10px;
  border: 1px solid #dce5d8;
  background: #f9fbf8;
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.sl-monitor-box.green {
  border-color: #bfe0c9;
  background: #f3faf5;
}
.sl-monitor-box.red {
  border-color: #f0c9c9;
  background: #fef8f8;
}
.sl-monitor-box.amber {
  border-color: #edd29d;
  background: #fffbf2;
}
.sl-monitor-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}
.sl-monitor-identity {
  display: flex;
  align-items: center;
  gap: 8px;
}
.sl-state-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  padding: 2px 9px;
  border-radius: 999px;
  background: #eef2ee;
  color: #475569;
}
.sl-state-pill.green {
  background: #e1f4e7;
  color: #1c5b43;
}
.sl-state-pill.red {
  background: #fdeaea;
  color: #a12c2c;
}
.sl-state-pill.amber {
  background: #fdf2da;
  color: #965b12;
}
.sl-state-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #94a3b8;
}
.sl-state-dot.green {
  background: #1c8759;
}
.sl-state-dot.red {
  background: #c83e3e;
}
.sl-state-dot.amber {
  background: #d98a1f;
}
.sl-state-dot.pulse {
  animation: sl-pdf-pulse 1.2s ease-in-out infinite;
}
.sl-source-chip {
  font-size: 11.5px;
  color: var(--muted);
}
.sl-monitor-hint {
  font-size: 12px;
  color: var(--muted);
  line-height: 1.5;
}
.sl-monitor-hint.error {
  color: #a12c2c;
}
.sl-monitor-footer {
  padding-top: 6px;
  border-top: 1px solid rgba(15, 23, 42, 0.06);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.sl-monitor-summary {
  font-size: 11.5px;
  color: var(--muted);
  word-break: break-all;
}

.sl-panel-actions-right {
  display: flex;
  justify-content: flex-end;
  margin-top: 4px;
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

@keyframes sl-pdf-pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.45; transform: scale(0.85); }
}

@media (prefers-reduced-motion: reduce) {
  .sl-mode-thumb,
  .sl-panel-swap-enter-active,
  .sl-panel-swap-leave-active,
  .sl-state-dot.pulse {
    transition: none;
    animation: none;
  }
}
</style>

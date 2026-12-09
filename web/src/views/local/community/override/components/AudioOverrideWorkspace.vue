<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import Icon from '../../../../../components/Icon.vue'

const props = defineProps<{
  examTitle: string
  examLevel: string
  examYear?: number
  examMonth?: number
  setNumber?: number
  hasAudio: boolean
  audioUrl: string
  audioMeta: { filename: string; size: number; shared_with?: string[]; source_layer: 'local' | 'official' } | null
  mediaBusy: boolean
  feedbackActive: boolean
}>()

const emit = defineEmits<{
  timeChange: [seconds: number]
  toggleFeedback: []
  uploadAudio: [file: File]
  revertAudio: []
}>()

const audioEl = ref<HTMLAudioElement | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const playing = ref(false)
const loading = ref(false)
const duration = ref(0)
const currentTime = ref(0)
const rate = ref(1)
const volume = ref(100)
const muted = ref(false)
const repeat = ref(false)
const pointA = ref<number | null>(null)
const pointB = ref<number | null>(null)
const loopAB = ref(false)
const playError = ref('')

const speeds = [0.75, 0.9, 1, 1.15, 1.25, 1.5]
const ready = computed(() => duration.value > 0 && !playError.value)
const segmentReady = computed(() => pointA.value !== null && pointB.value !== null && pointB.value > pointA.value + 0.5)
const segmentActive = computed(() => loopAB.value && segmentReady.value)

function fmtTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return '00:00'
  const total = Math.floor(sec)
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
}

function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

function togglePlay() {
  const el = audioEl.value
  if (!el) return
  if (playing.value) {
    el.pause()
  } else {
    void el.play().catch(() => { playError.value = '浏览器阻止了播放或音频无法解码，请重试。' })
  }
}

function seek(sec: number) {
  const el = audioEl.value
  if (!el || !ready.value) return
  const clamped = Math.max(0, Math.min(duration.value, sec))
  el.currentTime = clamped
  currentTime.value = clamped
  emit('timeChange', clamped)
}

function onSeekInput(event: Event) {
  seek(Number((event.target as HTMLInputElement).value))
}

function onVolumeInput(event: Event) {
  volume.value = Number((event.target as HTMLInputElement).value)
  muted.value = volume.value === 0
}

function syncTime() {
  const el = audioEl.value
  if (!el) return
  currentTime.value = el.currentTime
  emit('timeChange', el.currentTime)
  if (segmentActive.value && pointA.value !== null && pointB.value !== null && el.currentTime >= pointB.value) {
    el.currentTime = pointA.value
  }
}

function markA() {
  pointA.value = currentTime.value
  if (pointB.value !== null && pointB.value <= pointA.value + 0.5) {
    pointB.value = null
    loopAB.value = false
  }
}

function markB() {
  if (pointA.value === null) return
  if (currentTime.value <= pointA.value + 0.5) return
  pointB.value = currentTime.value
  loopAB.value = true
}

function clearSegment() {
  pointA.value = null
  pointB.value = null
  loopAB.value = false
}

function pickFile() {
  fileInput.value?.click()
}

function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) emit('uploadAudio', file)
}

watch(rate, val => { if (audioEl.value) audioEl.value.playbackRate = val })
watch([volume, muted], () => {
  if (!audioEl.value) return
  audioEl.value.muted = muted.value
  audioEl.value.volume = volume.value / 100
})
watch(() => props.audioUrl, () => {
  playing.value = false
  playError.value = ''
  currentTime.value = 0
  duration.value = 0
  clearSegment()
  emit('timeChange', 0)
})
</script>

<template>
  <div class="override-module-wrap mod-panel-card">
    <div class="override-content-toolbar override-part-toolbar">
      <div class="override-part-title">
        <h2>听力音频</h2>
        <span
          class="override-status part-title-status"
          :class="audioMeta?.source_layer === 'local' ? 'status-blue' : hasAudio ? 'status-green' : 'status-red'"
        >
          {{ audioMeta?.source_layer === 'local' ? '本地替换音频' : hasAudio ? '官方音频' : '未挂载音频' }}
        </span>
      </div>
      <div class="override-part-actions">
        <button
          type="button"
          class="secondary-button"
          :class="{ 'override-tool-active': feedbackActive }"
          :aria-pressed="feedbackActive"
          title="对当前听力音频报错，支持一键抓取当前播放时间点"
          @click="emit('toggleFeedback')"
        >
          <Icon name="flag" />音频报错
        </button>
        <button type="button" class="secondary-button" :disabled="mediaBusy" @click="pickFile">
          <Icon name="upload" />{{ hasAudio ? '替换本地音频' : '导入本地音频' }}
        </button>
        <button
          v-if="audioMeta?.source_layer === 'local'"
          type="button"
          class="secondary-button"
          :disabled="mediaBusy"
          @click="emit('revertAudio')"
        >
          还原官方音频
        </button>
      </div>
    </div>

    <input
      ref="fileInput"
      type="file"
      accept=".mp3,.m4a,.aac,.wav,.ogg,.flac,audio/*"
      class="sr-only"
      @change="onFileChange"
    />

    <div class="override-editor-scroll mod-audio-body">
      <template v-if="hasAudio">
        <div class="mod-audio-hero">
          <div class="mod-audio-cover" :class="{ 'is-playing': playing }" aria-hidden="true">
            <Icon name="headphones" />
          </div>
          <div class="mod-audio-info">
            <span class="override-eyebrow">
              {{ examLevel.toUpperCase() }}<template v-if="examYear"> · {{ examYear }}.{{ String(examMonth || 0).padStart(2, '0') }}</template>
              <template v-if="setNumber"> · 第 {{ setNumber }} 套</template>
            </span>
            <h3>{{ examTitle }}</h3>
            <p class="mod-audio-meta-line">
              <span>{{ audioMeta?.filename || '听力录音' }}</span>
              <span v-if="audioMeta?.size">· {{ fmtBytes(audioMeta.size) }}</span>
              <span>· {{ playError ? '加载失败' : loading ? '正在缓冲…' : playing ? '正在播放' : '已暂停' }}</span>
            </p>
            <p v-if="audioMeta?.shared_with?.length" class="mod-audio-shared">
              与 {{ audioMeta.shared_with.join('、') }} 共用同一套听力录音。
            </p>
          </div>
        </div>

        <div class="mod-audio-player-box">
          <div class="mod-audio-timeline">
            <input
              type="range"
              min="0"
              :max="duration || 1"
              step="0.1"
              :value="currentTime"
              :disabled="!ready"
              aria-label="听力播放进度"
              @input="onSeekInput"
            />
            <div class="mod-audio-times">
              <span>{{ fmtTime(currentTime) }}</span>
              <span>{{ fmtTime(duration) }}</span>
            </div>
          </div>

          <div class="mod-audio-controls">
            <button type="button" class="secondary-button" :disabled="!ready" @click="seek(currentTime - 10)">
              <Icon name="rewind" />-10s
            </button>
            <button type="button" class="primary-button mod-play-btn" :disabled="Boolean(playError)" @click="togglePlay">
              <Icon :name="playing ? 'pause' : 'play'" />{{ playing ? '暂停播放' : '开始播放' }}
            </button>
            <button type="button" class="secondary-button" :disabled="!ready" @click="seek(currentTime + 10)">
              <Icon name="forward" />+10s
            </button>
            <label class="mod-speed-select">
              倍速
              <select v-model.number="rate" aria-label="播放倍速">
                <option v-for="s in speeds" :key="s" :value="s">{{ s === 1 ? '1×' : `${s}×` }}</option>
              </select>
            </label>
            <button type="button" class="secondary-button" :class="{ 'override-tool-active': repeat }" @click="repeat = !repeat">
              <Icon name="repeat" />单曲循环
            </button>
            <div class="mod-vol">
              <button type="button" class="icon-button" :aria-label="muted ? '取消静音' : '静音'" @click="muted = !muted">
                <Icon :name="muted || volume === 0 ? 'volume-off' : 'volume'" />
              </button>
              <input type="range" min="0" max="100" :value="volume" aria-label="音量" @input="onVolumeInput" />
            </div>
          </div>

          <div class="mod-ab-bar">
            <span class="mod-ab-label">A–B 片段精听：</span>
            <button type="button" class="secondary-button" :disabled="!ready" @click="markA">
              设为 A 点（{{ pointA === null ? '—' : fmtTime(pointA) }}）
            </button>
            <button type="button" class="secondary-button" :disabled="!ready || pointA === null" @click="markB">
              设为 B 点（{{ pointB === null ? '—' : fmtTime(pointB) }}）
            </button>
            <button type="button" class="secondary-button" :class="{ 'override-tool-active': segmentActive }" :disabled="!segmentReady" @click="loopAB = !loopAB">
              {{ segmentActive ? '循环中' : '开启循环' }}
            </button>
            <button v-if="pointA !== null" type="button" class="text-button" @click="clearSegment">清除</button>
            <a v-if="audioUrl" class="text-button" :href="audioUrl" :download="audioMeta?.filename || 'listening.mp3'" style="margin-left:auto">
              下载音频
            </a>
          </div>
          <p v-if="playError" class="override-inline-error" role="alert">{{ playError }}</p>
        </div>

        <audio
          ref="audioEl"
          :key="audioUrl"
          :src="audioUrl"
          preload="metadata"
          :loop="repeat && !segmentActive"
          @loadedmetadata="duration = Number.isFinite(audioEl?.duration) ? audioEl!.duration : 0; loading = false"
          @durationchange="duration = Number.isFinite(audioEl?.duration) ? audioEl!.duration : 0"
          @timeupdate="syncTime"
          @play="playing = true"
          @playing="loading = false"
          @pause="playing = false; loading = false"
          @waiting="loading = true"
          @canplay="loading = false"
          @ended="playing = false"
          @error="playError = '音频加载失败，请检查文件是否损坏或重新导入本地音频。'; playing = false; loading = false"
        />
      </template>

      <div v-else class="override-empty">
        <Icon name="headphones" />
        <h2>尚未挂载听力音频</h2>
        <p>可以直接在此导入本地音频（MP3 / M4A / WAV / OGG / FLAC）立即试听，或点击右上角「音频报错」上报缺失。</p>
        <div class="override-empty-actions">
          <button type="button" class="primary-button" :disabled="mediaBusy" @click="pickFile">
            <Icon name="upload" />导入本地音频
          </button>
          <button type="button" class="secondary-button" @click="emit('toggleFeedback')">
            <Icon name="flag" />上报音频缺失
          </button>
        </div>
      </div>

      <div class="mod-card mod-audio-guide">
        <h3>校对与报错建议</h3>
        <p>右侧可实时对照本卷<strong>听力试题</strong>或<strong>原始 PDF</strong>。试听中发现杂音、截断或与试题不匹配时，点击顶部「音频报错」，可在右侧一键抓取当前精确播放时间点。</p>
      </div>
    </div>
  </div>
</template>

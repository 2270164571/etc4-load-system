<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { OrbitGeometry, SpeechSentence } from '../types'
import { tokenizeSentenceWords } from '../utils/speechUtils'

const props = defineProps<{
  open: boolean
  geometry: OrbitGeometry
  speechTitle: string
  sentences: SpeechSentence[]
  activeIndex: number
  zhHidden: boolean
  isPlaying: boolean
  selectedWord: string | null
}>()

const emit = defineEmits<{
  close: []
  selectSentence: [index: number]
  stepSentence: [delta: number]
  toggleTranslation: []
  togglePlay: []
  clickWord: [word: string, el: HTMLElement]
}>()

const scrollRef = ref<HTMLElement | null>(null)
const hoveredIdx = ref<number | null>(null)

interface ArticleSentenceEntry {
  sentence: SpeechSentence
  index: number
  tokens: ReturnType<typeof tokenizeSentenceWords>
}

interface ArticleParagraph {
  id: string
  items: ArticleSentenceEntry[]
}

const paragraphs = computed<ArticleParagraph[]>(() => {
  const list = props.sentences
  if (!list.length) return []
  const groups: ArticleParagraph[] = []
  const chunkSize = list.length <= 6 ? 3 : 4
  for (let i = 0; i < list.length; i += chunkSize) {
    const slice = list.slice(i, i + chunkSize)
    groups.push({
      id: `para-${i}`,
      items: slice.map((sentence, offset) => ({
        sentence,
        index: i + offset,
        tokens: tokenizeSentenceWords(sentence.en),
      })),
    })
  }
  return groups
})

const totalWords = computed(() =>
  props.sentences.reduce((acc, s) => acc + s.en.trim().split(/\s+/).filter(Boolean).length, 0),
)

const cardStyle = computed(() => {
  const { width: w, height: h, lowerTop, controlsCenterX } = props.geometry
  const maxWidth = props.zhHidden ? 720 : 960
  const maxAvailHalf = Math.max(160, Math.min(controlsCenterX - 24, w - controlsCenterX - 24))
  const safeW = Math.min(maxWidth, Math.floor(maxAvailHalf * 2))
  const bottomGap = Math.max(152, h - lowerTop + 18)
  return {
    left: `${controlsCenterX}px`,
    width: `${safeW}px`,
    top: '56px',
    bottom: `${bottomGap}px`,
  }
})

function handleWordClick(word: string, ev: MouseEvent) {
  const target = ev.currentTarget as HTMLElement | null
  if (!target) return
  emit('clickWord', word, target)
}

function handleSentenceJump(index: number) {
  emit('selectSentence', index)
}

function scrollActiveIntoView(instant = false) {
  if (!props.open) return
  void nextTick(() => {
    const container = scrollRef.value
    if (!container) return
    const activeEl = container.querySelector('.sl-fa-sent.active') as HTMLElement | null
    if (!activeEl) return
    const containerRect = container.getBoundingClientRect()
    const elRect = activeEl.getBoundingClientRect()
    const elOffsetTop = elRect.top - containerRect.top + container.scrollTop
    const targetTop = Math.max(
      0,
      Math.min(
        container.scrollHeight - container.clientHeight,
        elOffsetTop + elRect.height / 2 - container.clientHeight * 0.38,
      ),
    )
    container.scrollTo({
      top: targetTop,
      behavior: instant ? 'auto' : 'smooth',
    })
  })
}

let wheelLock = false

function onArticleWheel(ev: WheelEvent) {
  if (Math.abs(ev.deltaY) < 12 || wheelLock) return
  wheelLock = true
  emit('stepSentence', ev.deltaY > 0 ? 1 : -1)
  window.setTimeout(() => {
    wheelLock = false
  }, 170)
}

watch(
  () => [props.open, props.activeIndex, props.zhHidden] as const,
  ([isOpen], prev) => {
    if (isOpen) {
      const justOpened = !prev?.[0]
      scrollActiveIntoView(justOpened)
    }
  },
)
</script>

<template>
  <Transition name="sl-fa-modal">
    <section
      v-if="open"
      class="sl-fa-card"
      :class="{ bilingual: !zhHidden }"
      :style="cardStyle"
      role="dialog"
      aria-label="完整文章阅读窗口"
      @click.stop
      @wheel.prevent.stop="onArticleWheel"
    >
      <div ref="scrollRef" class="sl-fa-scroll">
        <div v-if="!sentences.length" class="sl-fa-empty">
          当前文稿暂无句子内容
        </div>

        <div
          v-else
          class="sl-fa-body"
          :class="{ bilingual: !zhHidden }"
        >
          <div
            v-for="para in paragraphs"
            :key="para.id"
            class="sl-fa-para-row"
            :class="{ bilingual: !zhHidden }"
          >
            <p class="sl-fa-para sl-fa-en-para">
              <template v-for="(entry, idxInPara) in para.items" :key="entry.sentence.id">
                <span
                  class="sl-fa-sent"
                  :class="{
                    active: entry.index === activeIndex,
                    hovered: hoveredIdx === entry.index,
                  }"
                  @mouseenter="hoveredIdx = entry.index"
                  @mouseleave="hoveredIdx = null"
                  @dblclick="handleSentenceJump(entry.index)"
                >
                  <button
                    type="button"
                    class="sl-fa-idx-dot"
                    :title="`定位到第 ${entry.index + 1} 句`"
                    @click.stop="handleSentenceJump(entry.index)"
                  >
                    {{ entry.index + 1 }}
                  </button>
                  <template v-for="(tok, tIdx) in entry.tokens" :key="tIdx">
                    <span
                      v-if="tok.clickable"
                      class="sl-fa-word"
                      :class="{ selected: selectedWord === tok.clean.toLowerCase() }"
                      @click.stop="handleWordClick(tok.clean, $event)"
                    >{{ tok.raw }}</span>
                    <template v-else>{{ tok.raw }}</template>
                  </template>
                </span><template v-if="idxInPara < para.items.length - 1">{{ ' ' }}</template>
              </template>
            </p>

            <Transition name="sl-fa-col">
              <p v-if="!zhHidden" class="sl-fa-para sl-fa-zh-para">
                <template v-for="entry in para.items" :key="`zh-${entry.sentence.id}`">
                  <span
                    class="sl-fa-sent sl-fa-zh-sent"
                    :class="{
                      active: entry.index === activeIndex,
                      hovered: hoveredIdx === entry.index,
                    }"
                    :title="`点击定位到第 ${entry.index + 1} 句`"
                    @mouseenter="hoveredIdx = entry.index"
                    @mouseleave="hoveredIdx = null"
                    @click="handleSentenceJump(entry.index)"
                  >
                    {{ entry.sentence.zh || '（暂无中文译文）' }}
                  </span>
                </template>
              </p>
            </Transition>
          </div>
        </div>
      </div>
    </section>
  </Transition>
</template>

<style scoped>
.sl-fa-card {
  position: absolute;
  transform: translateX(-50%);
  z-index: 16;
  display: flex;
  flex-direction: column;
  border-radius: 20px;
  background: rgba(255, 254, 250, 0.94);
  border: 1px solid rgba(24, 60, 52, 0.14);
  box-shadow:
    0 24px 56px rgba(17, 46, 39, 0.14),
    0 4px 16px rgba(17, 46, 39, 0.06);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
  overflow: hidden;
  transition:
    width 320ms cubic-bezier(0.16, 1, 0.3, 1),
    left 320ms cubic-bezier(0.16, 1, 0.3, 1);
}

.sl-fa-scroll {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  padding: 26px 30px;
}

.sl-fa-empty {
  padding: 40px 0;
  text-align: center;
  color: var(--muted, #6f7c75);
  font-size: 13.5px;
}

.sl-fa-body {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.sl-fa-para-row {
  display: grid;
  grid-template-columns: 1fr;
  gap: 0;
}

.sl-fa-para-row.bilingual {
  grid-template-columns: minmax(0, 1.08fr) minmax(0, 0.92fr);
  gap: 28px;
  align-items: start;
}

.sl-fa-para {
  margin: 0;
  text-indent: 0;
}

.sl-fa-en-para {
  font-family: Georgia, 'Times New Roman', 'Noto Serif', serif;
  font-size: 20px;
  line-height: 1.85;
  color: #1f2e28;
  text-align: justify;
}

.sl-fa-zh-para {
  font-size: 16.5px;
  line-height: 1.85;
  color: #46574f;
  padding-left: 20px;
  border-left: 1px dashed rgba(35, 91, 75, 0.16);
}

.sl-fa-sent {
  border-radius: 5px;
  padding: 1px 2px;
  transition: background-color 160ms ease, color 160ms ease;
}

.sl-fa-sent.hovered {
  background: rgba(35, 91, 75, 0.08);
}

.sl-fa-sent.active {
  background: rgba(214, 232, 217, 0.56);
  box-shadow: 0 0 0 1px rgba(35, 91, 75, 0.14);
}

.sl-fa-zh-sent {
  cursor: pointer;
}

.sl-fa-idx-dot {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 19px;
  height: 19px;
  padding: 0 5px;
  margin-right: 5px;
  vertical-align: 2px;
  border-radius: 999px;
  border: 0;
  background: rgba(35, 91, 75, 0.1);
  color: var(--green, #235b4b);
  font-family: system-ui, -apple-system, sans-serif;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease, transform 120ms ease;
}

.sl-fa-idx-dot:hover,
.sl-fa-sent.active .sl-fa-idx-dot {
  background: var(--green, #235b4b);
  color: #ffffff;
}

.sl-fa-word {
  cursor: pointer;
  border-radius: 4px;
  transition: background-color 120ms ease, color 120ms ease;
}

.sl-fa-word:hover {
  background: rgba(35, 91, 75, 0.12);
  color: var(--green, #235b4b);
}

.sl-fa-word.selected {
  background: rgba(35, 91, 75, 0.2);
  color: var(--green, #235b4b);
}

.sl-fa-foot {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 9px 18px;
  font-size: 11.5px;
  color: var(--muted, #6f7c75);
  border-top: 1px solid rgba(24, 60, 52, 0.08);
  background: rgba(248, 250, 245, 0.72);
}

/* Modal & Column Transitions */
.sl-fa-modal-enter-active {
  transition:
    opacity 260ms cubic-bezier(0.16, 1, 0.3, 1),
    transform 280ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-fa-modal-leave-active {
  transition:
    opacity 180ms ease,
    transform 200ms ease;
}
.sl-fa-modal-enter-from,
.sl-fa-modal-leave-to {
  opacity: 0;
  transform: translateX(-50%) translateY(10px) scale(0.975);
}

.sl-fa-col-enter-active {
  transition:
    opacity 240ms cubic-bezier(0.16, 1, 0.3, 1),
    transform 240ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-fa-col-leave-active {
  transition: opacity 140ms ease;
}
.sl-fa-col-enter-from {
  opacity: 0;
  transform: translateX(10px);
}
.sl-fa-col-leave-to {
  opacity: 0;
}

@media (max-width: 720px) {
  .sl-fa-para-row.bilingual {
    grid-template-columns: 1fr;
    gap: 10px;
  }
  .sl-fa-col-headers {
    display: none;
  }
  .sl-fa-zh-para {
    padding-left: 12px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .sl-fa-card,
  .sl-fa-modal-enter-active,
  .sl-fa-modal-leave-active,
  .sl-fa-col-enter-active,
  .sl-fa-col-leave-active {
    transition: none;
  }
}
</style>

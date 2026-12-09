<script setup lang="ts">
import { computed } from 'vue'
import type { WordLookupResult } from '../types'

const props = defineProps<{
  open: boolean
  result: WordLookupResult | null
  anchorRect: { left: number; top: number; bottom: number; width: number } | null
}>()

defineEmits<{
  close: []
  replay: [word: string]
}>()

const popoverStyle = computed(() => {
  if (!props.anchorRect) return {}
  const width = 280
  const vw = typeof window !== 'undefined' ? window.innerWidth : 1280
  const left = Math.max(12, Math.min(vw - width - 12, props.anchorRect.left + props.anchorRect.width / 2 - width / 2))
  const placeBelow = props.anchorRect.top < 190
  const top = placeBelow ? props.anchorRect.bottom + 8 : props.anchorRect.top - 8
  return {
    left: `${left}px`,
    top: `${top}px`,
    transform: placeBelow ? 'none' : 'translateY(-100%)',
  }
})
</script>

<template>
  <Teleport to="body">
    <Transition name="sl-pop-fade">
      <div v-if="open && result" class="sl-popover-backdrop" @click="$emit('close')">
      <div
        class="sl-word-popover"
        :style="popoverStyle"
        role="dialog"
        aria-label="单词基础信息"
        @click.stop
      >
        <div class="sl-pop-head">
          <div>
            <span class="sl-pop-word">{{ result.word }}</span>
            <span v-if="result.lemma !== result.word.toLowerCase()" class="sl-pop-lemma">
              → {{ result.lemma }}
            </span>
            <div class="sl-pop-ipa">{{ result.ipa }}</div>
          </div>

          <button
            type="button"
            class="sl-pop-speak"
            title="重听单词发音"
            aria-label="重听单词发音"
            @click="$emit('replay', result.word)"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <path d="M3 9h4l5-5v16l-5-5H3V9Zm13-2a7 7 0 0 1 0 10M16 10a3 3 0 0 1 0 4" />
            </svg>
          </button>
        </div>

        <ul class="sl-pop-defs">
          <li v-for="(def, idx) in result.definitions" :key="idx">
            <span class="sl-pop-pos">{{ def.pos }}</span>
            <span class="sl-pop-meaning">{{ def.meaning }}</span>
            <span v-if="def.isContextual" class="sl-pop-ctx">本句</span>
          </li>
        </ul>
      </div>
    </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.sl-popover-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
}
.sl-word-popover {
  position: fixed;
  width: 280px;
  background: var(--paper);
  border: 1px solid #c5d4be;
  border-radius: 11px;
  padding: 12px 14px;
  box-shadow: 0 14px 32px rgba(24, 60, 52, 0.16);
}
.sl-pop-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}
.sl-pop-word {
  font-size: 16px;
  font-weight: 700;
  color: var(--ink);
}
.sl-pop-lemma {
  margin-left: 6px;
  font-size: 12px;
  color: var(--muted);
}
.sl-pop-ipa {
  margin-top: 2px;
  font-size: 12px;
  color: var(--muted);
  font-family: 'Segoe UI', 'Lucida Sans Unicode', sans-serif;
}
.sl-pop-speak {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  border: 1px solid var(--line);
  background: #f4f7f0;
  display: grid;
  place-items: center;
  color: var(--green);
  flex-shrink: 0;
}
.sl-pop-speak svg {
  width: 15px;
  height: 15px;
}
.sl-pop-defs {
  list-style: none;
  margin: 10px 0 0;
  padding: 8px 0 0;
  border-top: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 12.5px;
}
.sl-pop-defs li {
  display: flex;
  align-items: baseline;
  gap: 6px;
  line-height: 1.45;
}
.sl-pop-pos {
  color: var(--green);
  font-weight: 600;
  flex-shrink: 0;
}
.sl-pop-meaning {
  color: var(--ink);
  flex: 1;
}
.sl-pop-ctx {
  flex-shrink: 0;
  font-size: 10px;
  padding: 1px 5px;
  border-radius: 4px;
  background: #d8e7c9;
  color: var(--green);
  font-weight: 600;
}
.sl-pop-fade-enter-active {
  transition: opacity 150ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-pop-fade-leave-active {
  transition: opacity 110ms ease;
}
.sl-pop-fade-enter-from,
.sl-pop-fade-leave-to {
  opacity: 0;
}
.sl-pop-fade-enter-active .sl-word-popover {
  transition: translate 160ms cubic-bezier(0.16, 1, 0.3, 1), opacity 150ms ease;
}
.sl-pop-fade-leave-active .sl-word-popover {
  transition: translate 110ms ease, opacity 110ms ease;
}
.sl-pop-fade-enter-from .sl-word-popover,
.sl-pop-fade-leave-to .sl-word-popover {
  translate: 0 6px;
  opacity: 0;
}
@media (prefers-reduced-motion: reduce) {
  .sl-pop-fade-enter-from .sl-word-popover,
  .sl-pop-fade-leave-to .sl-word-popover {
    translate: 0 0;
  }
}
</style>

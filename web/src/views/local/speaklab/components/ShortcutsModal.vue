<script setup lang="ts">
defineProps<{
  open: boolean
}>()

defineEmits<{
  close: []
}>()

const SHORTCUT_GROUPS = [
  {
    title: '播放与跟读控制',
    items: [
      { keys: ['Space'], desc: '播放 / 暂停当前句示范音频' },
      { keys: ['R'], desc: '开始 / 停止麦克风跟读录音与评测' },
      { keys: ['L'], desc: '开启 / 退出 0.7× 慢速精听模式' },
      { keys: ['↑', '↓'], desc: '聚焦倍速滚轮时以 0.1× 步进调速' },
      { keys: ['双击滚轮'], desc: '一键恢复 1.0× 标准语速' },
    ],
  },
  {
    title: '句段导航与辅助工具',
    items: [
      { keys: ['←', '→'], desc: '切换上一句 / 下一句（重点难句模式下聚焦筛选句段）' },
      { keys: ['滚轮'], desc: '在声学舞台区域顺滑切换上下文句' },
      { keys: ['T'], desc: '快捷显示 / 隐藏中文译文' },
      { keys: ['K'], desc: '快捷开启 / 关闭重点难句强化模式' },
      { keys: ['Esc'], desc: '关闭当前悬浮卡片或弹窗' },
    ],
  },
] as const
</script>

<template>
  <Teleport to="body">
    <Transition name="sl-modal-fade">
      <div
        v-if="open"
        class="sl-sc-backdrop"
        role="dialog"
        aria-modal="true"
        aria-label="快捷键指南"
        @click="$emit('close')"
      >
      <div class="sl-sc-card" @click.stop>
        <header class="sl-sc-head">
          <div class="sl-sc-head-left">
            <span class="sl-sc-icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <rect x="2" y="6" width="20" height="12" rx="2" />
                <path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14h8" />
              </svg>
            </span>
            <div>
              <h3 class="sl-sc-title">快捷键指南</h3>
              <p class="sl-sc-sub">单手高频键盘控制，练习过程无需离开键盘</p>
            </div>
          </div>
          <button
            type="button"
            class="sl-sc-close"
            aria-label="关闭快捷键指南"
            title="关闭 (Esc)"
            @click="$emit('close')"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
              <path d="M18 6 6 18M6 6l12 12" />
            </svg>
          </button>
        </header>

        <div class="sl-sc-grid">
          <section v-for="group in SHORTCUT_GROUPS" :key="group.title" class="sl-sc-group">
            <h4 class="sl-sc-group-title">{{ group.title }}</h4>
            <div class="sl-sc-list">
              <div v-for="item in group.items" :key="item.desc" class="sl-sc-row">
                <span class="sl-sc-desc">{{ item.desc }}</span>
                <span class="sl-sc-keys">
                  <kbd v-for="k in item.keys" :key="k" class="sl-kbd">{{ k }}</kbd>
                </span>
              </div>
            </div>
          </section>
        </div>
      </div>
    </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.sl-sc-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(24, 60, 52, 0.22);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}
.sl-sc-card {
  width: min(680px, 100%);
  border-radius: 22px;
  background: rgba(255, 254, 250, 0.98);
  border: 1px solid #cedbcb;
  box-shadow:
    0 26px 60px -14px rgba(24, 60, 52, 0.25),
    0 8px 22px -4px rgba(24, 60, 52, 0.08);
  overflow: hidden;
}
.sl-sc-head {
  padding: 15px 18px;
  border-bottom: 1px solid var(--line);
  background: linear-gradient(180deg, rgba(244, 248, 241, 0.92) 0%, rgba(255, 254, 250, 0.72) 100%);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.sl-sc-head-left {
  display: flex;
  align-items: center;
  gap: 11px;
}
.sl-sc-icon {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: rgba(35, 91, 75, 0.1);
  color: var(--green);
  display: flex;
  align-items: center;
  justify-content: center;
}
.sl-sc-icon svg {
  width: 18px;
  height: 18px;
}
.sl-sc-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: var(--ink);
}
.sl-sc-sub {
  margin: 2px 0 0;
  font-size: 11.5px;
  color: var(--muted);
}
.sl-sc-close {
  width: 30px;
  height: 30px;
  border: 0;
  border-radius: 9px;
  background: transparent;
  color: var(--muted);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
.sl-sc-close:hover {
  background: rgba(35, 91, 75, 0.08);
  color: var(--ink);
}
.sl-sc-close svg {
  width: 15px;
  height: 15px;
}
.sl-sc-grid {
  padding: 16px 18px 18px;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
@media (max-width: 640px) {
  .sl-sc-grid {
    grid-template-columns: 1fr;
  }
}
.sl-sc-group {
  border: 1px solid #dce6d7;
  border-radius: 15px;
  background: rgba(255, 255, 255, 0.85);
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.sl-sc-group-title {
  margin: 0;
  font-size: 12px;
  font-weight: 700;
  color: var(--green);
  letter-spacing: 0.02em;
}
.sl-sc-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sl-sc-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.sl-sc-desc {
  font-size: 12px;
  line-height: 1.4;
  color: var(--ink);
}
.sl-sc-keys {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}
.sl-kbd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 24px;
  height: 22px;
  padding: 0 6px;
  border-radius: 6px;
  border: 1px solid #c6d5c2;
  background: #f4f8f1;
  color: var(--ink);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11px;
  font-weight: 600;
  box-shadow: 0 1px 0 #c6d5c2;
}
.sl-modal-fade-enter-active {
  transition: opacity 200ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-modal-fade-leave-active {
  transition: opacity 150ms ease;
}
.sl-modal-fade-enter-from,
.sl-modal-fade-leave-to {
  opacity: 0;
}
.sl-modal-fade-enter-active .sl-sc-card {
  transition:
    opacity 220ms cubic-bezier(0.16, 1, 0.3, 1),
    transform 240ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-modal-fade-leave-active .sl-sc-card {
  transition:
    opacity 140ms ease,
    transform 150ms ease;
}
.sl-modal-fade-enter-from .sl-sc-card,
.sl-modal-fade-leave-to .sl-sc-card {
  opacity: 0;
  transform: translateY(10px) scale(0.97);
}
@media (prefers-reduced-motion: reduce) {
  .sl-modal-fade-enter-from .sl-sc-card,
  .sl-modal-fade-leave-to .sl-sc-card {
    transform: none;
  }
}
</style>

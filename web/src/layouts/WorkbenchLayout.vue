<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import Icon from '../components/Icon.vue'

const props = defineProps<{ selectedCount: number; busyCount: number; syncAlertCount?: number }>()
defineEmits<{ tasks: [] }>()

const route = useRoute()
const topbarRef = ref<HTMLElement | null>(null)
const navRef = ref<HTMLElement | null>(null)
const isBrandCompact = ref(false)
const isIconOnly = ref(false)
const isBrandIconOnly = ref(false)

let resizeObserver: ResizeObserver | null = null
let measuring = false

function hasOverflow(topbar: HTMLElement, nav: HTMLElement | null): boolean {
  if (topbar.scrollWidth > topbar.clientWidth + 1) return true
  if (nav && nav.scrollWidth > nav.clientWidth + 1) return true
  return false
}

function updateResponsiveMode() {
  if (measuring) return
  const topbar = topbarRef.value
  const nav = navRef.value
  if (!topbar || topbar.clientWidth === 0) return

  measuring = true
  try {
    topbar.classList.remove('topbar--brand-compact', 'topbar--icon-only', 'topbar--brand-icon-only')

    let brandCompact = false
    let iconOnly = false
    let brandIconOnly = false

    if (hasOverflow(topbar, nav)) {
      brandCompact = true
      topbar.classList.add('topbar--brand-compact')

      if (hasOverflow(topbar, nav)) {
        iconOnly = true
        topbar.classList.add('topbar--icon-only')

        if (hasOverflow(topbar, nav)) {
          brandIconOnly = true
          topbar.classList.add('topbar--brand-icon-only')
        }
      }
    }

    isBrandCompact.value = brandCompact
    isIconOnly.value = iconOnly
    isBrandIconOnly.value = brandIconOnly
  } finally {
    measuring = false
  }
}

onMounted(() => {
  updateResponsiveMode()
  if (typeof ResizeObserver !== 'undefined' && topbarRef.value) {
    resizeObserver = new ResizeObserver(() => {
      updateResponsiveMode()
    })
    resizeObserver.observe(topbarRef.value)
  }
  window.addEventListener('resize', updateResponsiveMode, { passive: true })
  if (typeof document !== 'undefined' && document.fonts?.ready) {
    void document.fonts.ready.then(() => updateResponsiveMode())
  }
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
  window.removeEventListener('resize', updateResponsiveMode)
})

watch(
  () => [props.selectedCount, props.busyCount, props.syncAlertCount],
  () => {
    void nextTick(() => updateResponsiveMode())
  },
)
</script>
<template>
  <div class="app-shell">
    <header
      ref="topbarRef"
      class="topbar"
      :class="{
        'topbar--brand-compact': isBrandCompact,
        'topbar--icon-only': isIconOnly,
        'topbar--brand-icon-only': isBrandIconOnly,
      }"
    >
      <RouterLink
        class="brand"
        to="/"
        aria-label="卷册 四六级试卷工作台"
        :title="isBrandIconOnly ? '卷册 · 四六级试卷工作台' : undefined"
      >
        <span class="brand-mark"><Icon name="book" /></span>
        <span class="brand-title">卷册<span class="brand-sub">四六级试卷工作台</span></span>
      </RouterLink>
      <nav ref="navRef" class="step-nav" aria-label="工作台页面">
        <RouterLink
          to="/"
          class="step-link"
          exact-active-class="active"
          aria-label="选择试卷"
          :title="isIconOnly ? '选择试卷' : undefined"
        >
          <span class="step-number">1</span>
          <span class="nav-label">选择试卷</span>
          <Transition name="pop-fade"><span v-if="selectedCount" class="selection-count">{{ selectedCount }}</span></Transition>
        </RouterLink>
        <span class="step-connector" aria-hidden="true"></span>
        <span
          class="step-link step-static"
          :class="{ active: route.name === 'export' }"
          :aria-current="route.name === 'export' ? 'step' : undefined"
          aria-disabled="true"
          aria-label="配置与导出"
          :title="route.name === 'export' ? (isIconOnly ? '配置与导出' : undefined) : '配置与导出：请先选择试卷后点击“下一步：配置与导出”按钮进入'"
        >
          <span class="step-number">2</span>
          <span class="nav-label">配置与导出</span>
        </span>
        <span class="step-connector" aria-hidden="true"></span>
        <RouterLink
          to="/sync"
          class="step-link"
          active-class="active"
          aria-label="版本同步"
          :title="isIconOnly ? '版本同步' : undefined"
        >
          <Icon name="sync" />
          <span class="nav-label">版本同步</span>
          <Transition name="pop-fade"><span v-if="syncAlertCount" class="nav-dot">{{ syncAlertCount }}</span></Transition>
        </RouterLink>
        <RouterLink
          to="/patches"
          class="step-link"
          active-class="active"
          aria-label="社区补丁"
          :title="isIconOnly ? '社区补丁' : undefined"
        >
          <Icon name="layers" />
          <span class="nav-label">社区补丁</span>
        </RouterLink>
        <RouterLink
          to="/feedback"
          class="step-link"
          active-class="active"
          aria-label="报错纠错"
          :title="isIconOnly ? '报错纠错' : undefined"
        >
          <Icon name="flag" />
          <span class="nav-label">报错纠错</span>
        </RouterLink>
        <RouterLink
          to="/system-feedback"
          class="step-link"
          active-class="active"
          aria-label="系统反馈"
          :title="isIconOnly ? '系统反馈' : undefined"
        >
          <Icon name="alert" />
          <span class="nav-label">系统反馈</span>
        </RouterLink>
        <RouterLink
          to="/submissions"
          class="step-link"
          active-class="active"
          aria-label="投稿贡献"
          :title="isIconOnly ? '投稿贡献' : undefined"
        >
          <Icon name="upload" />
          <span class="nav-label">投稿贡献</span>
        </RouterLink>
        <RouterLink
          to="/settings"
          class="step-link"
          active-class="active"
          aria-label="设置与媒体"
          :title="isIconOnly ? '设置与媒体' : undefined"
        >
          <Icon name="sliders" />
          <span class="nav-label">设置与媒体</span>
        </RouterLink>
        <RouterLink
          to="/speaklab"
          class="step-link"
          active-class="active"
          aria-label="口语跟读"
          :title="isIconOnly ? '口语跟读' : undefined"
        >
          <Icon name="headphones" />
          <span class="nav-label">口语跟读</span>
        </RouterLink>
      </nav>
      <button
        class="task-button secondary-button"
        aria-label="任务中心"
        :title="isIconOnly ? '任务中心' : undefined"
        @click="$emit('tasks')"
      >
        <Icon name="tasks" />
        <span class="nav-label">任务中心</span>
        <Transition name="pop-fade"><span v-if="busyCount" class="task-badge">{{ busyCount }}</span></Transition>
      </button>
    </header>
    <main class="workbench-main" :class="{ 'is-flush': route.name === 'speaklab' }"><slot /></main>
  </div>
</template>

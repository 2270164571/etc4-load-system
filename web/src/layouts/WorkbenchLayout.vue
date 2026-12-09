<script setup lang="ts">
import { RouterLink, useRoute } from 'vue-router'
import Icon from '../components/Icon.vue'
defineProps<{ selectedCount: number; busyCount: number; syncAlertCount?: number }>()
defineEmits<{ tasks: [] }>()
const route = useRoute()
</script>
<template>
  <div class="app-shell">
    <header class="topbar">
      <RouterLink class="brand" to="/"><span class="brand-mark"><Icon name="book" /></span><span>卷册<span class="brand-sub">四六级试卷工作台</span></span></RouterLink>
      <nav class="step-nav" aria-label="工作台页面">
        <RouterLink to="/" class="step-link" exact-active-class="active"><span class="step-number">1</span>选择试卷<Transition name="pop-fade"><span v-if="selectedCount" class="selection-count">{{ selectedCount }}</span></Transition></RouterLink>
        <span class="step-connector" aria-hidden="true"></span>
        <span
          class="step-link step-static"
          :class="{ active: route.name === 'export' }"
          :aria-current="route.name === 'export' ? 'step' : undefined"
          aria-disabled="true"
          :title="route.name === 'export' ? undefined : '请先选择试卷后点击“下一步：配置与导出”按钮进入'"
        ><span class="step-number">2</span>配置与导出</span>
        <span class="step-connector" aria-hidden="true"></span>
        <RouterLink to="/sync" class="step-link" active-class="active"><Icon name="sync" />版本同步<Transition name="pop-fade"><span v-if="syncAlertCount" class="nav-dot">{{ syncAlertCount }}</span></Transition></RouterLink>
        <RouterLink to="/patches" class="step-link" active-class="active"><Icon name="layers" />社区补丁</RouterLink>
        <RouterLink to="/feedback" class="step-link" active-class="active"><Icon name="flag" />报错纠错</RouterLink>
        <RouterLink to="/system-feedback" class="step-link" active-class="active"><Icon name="alert" />系统反馈</RouterLink>
        <RouterLink to="/submissions" class="step-link" active-class="active"><Icon name="upload" />投稿贡献</RouterLink>
        <RouterLink to="/settings" class="step-link" active-class="active"><Icon name="sliders" />设置与媒体</RouterLink>
        <RouterLink to="/speaklab" class="step-link" active-class="active"><Icon name="headphones" />口语跟读</RouterLink>
      </nav>
      <button class="task-button secondary-button" @click="$emit('tasks')"><Icon name="tasks" />任务中心<Transition name="pop-fade"><span v-if="busyCount" class="task-badge">{{ busyCount }}</span></Transition></button>
    </header>
    <main class="workbench-main" :class="{ 'is-flush': route.name === 'speaklab' }"><slot /></main>
  </div>
</template>

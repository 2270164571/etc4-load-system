<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { AppUpdateCheckResult, AppUpdateStatus } from '../../../../api/community-types'
import Icon from '../../../../components/Icon.vue'

const props = defineProps<{
  status: AppUpdateStatus | null
  checkResult: AppUpdateCheckResult | null
  busy: boolean
  checking: boolean
  applying: boolean
  rollingBack: boolean
  saveState?: 'idle' | 'saving' | 'saved' | 'error'
  saveMessage?: string
  banner?: { tone: 'ok' | 'error' | 'info'; text: string } | null
}>()

const emit = defineEmits<{
  saveBaseUrl: [url: string]
  check: []
  apply: []
  rollback: []
}>()

const customUrl = ref('')

watch(
  () => props.status?.update_base_url,
  (val) => {
    customUrl.value = val ?? ''
  },
  { immediate: true },
)

const installModeLabel = computed(() => {
  const mode = props.status?.install_mode
  if (mode === 'windows_exe') return 'Windows 安装版'
  if (mode === 'macos_app') return 'macOS 应用'
  if (mode === 'linux_bin') return 'Linux 二进制'
  return '源码运行'
})

const badgeMeta = computed(() => {
  if (props.status?.pending_restart) {
    return { label: `v${props.status.staged_version} 待重启生效`, cls: 'saving' }
  }
  if (props.checkResult?.update_available) {
    return { label: `发现 v${props.checkResult.latest_version}`, cls: 'saving' }
  }
  if (props.status?.app_version) {
    return { label: `v${props.status.app_version}`, cls: 'saved' }
  }
  return { label: '加载中…', cls: 'neutral' }
})

function fmtSize(bytes: number): string {
  if (!bytes || bytes <= 0) return ''
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function onUrlChange() {
  emit('saveBaseUrl', customUrl.value.trim())
}
</script>

<template>
  <div class="comm-card app-update-card">
    <div class="sl-card-head">
      <div>
        <h2>软件版本与增量热更新</h2>
        <p class="small muted" style="margin:4px 0 0">
          统一通过 Cloudflare 网关从 GitHub Releases 拉取更新，日常迭代支持 1–3 MB 轻量热更新，无需重装整包。
        </p>
      </div>
      <div class="app-upd-pills">
        <span v-if="saveState && saveState !== 'idle'" class="sl-save-pill" :class="saveState">
          {{ saveState === 'saving' ? '正在保存…' : saveState === 'error' ? saveMessage || '保存失败' : saveMessage || '已自动保存' }}
        </span>
        <span class="sl-save-pill" :class="badgeMeta.cls">{{ badgeMeta.label }}</span>
      </div>
    </div>

    <div v-if="banner" class="sl-test-banner" :class="banner.tone">
      {{ banner.text }}
    </div>

    <div class="app-upd-meta-grid">
      <div class="app-upd-meta-item">
        <span class="small muted">当前运行版本</span>
        <strong>v{{ status?.app_version || '--' }}</strong>
        <span class="small muted">内置 v{{ status?.builtin_version || '--' }} · 运行时 v{{ status?.runtime_version ?? 1 }}</span>
      </div>
      <div class="app-upd-meta-item">
        <span class="small muted">运行形态</span>
        <strong>{{ installModeLabel }}</strong>
        <span class="small muted">{{ status?.active_overlay ? '已加载热更新层' : '正在运行内置版本' }}</span>
      </div>
      <div class="app-upd-meta-item app-upd-meta-wide">
        <label for="app-update-gateway" class="small muted">更新网关地址（留空自动复用同步通道网关）</label>
        <input
          id="app-update-gateway"
          v-model="customUrl"
          class="comm-input"
          :placeholder="status?.effective_base_url || 'https://api.2270164.xyz'"
          @change="onUrlChange"
        />
      </div>
    </div>

    <div v-if="checkResult && checkResult.update_available" class="app-upd-release-box">
      <div class="app-upd-release-head">
        <strong>发现新版本 v{{ checkResult.latest_version }}</strong>
        <span class="small muted">
          {{ checkResult.update_type === 'incremental' ? `增量包 ${fmtSize(checkResult.bundle.size)}` : '需下载新版安装包' }}
          <template v-if="checkResult.published_at"> · {{ checkResult.published_at.slice(0, 10) }}</template>
        </span>
      </div>
      <ul v-if="checkResult.changelog.length" class="app-upd-changelog">
        <li v-for="(line, idx) in checkResult.changelog" :key="idx">{{ line }}</li>
      </ul>
    </div>

    <div class="app-upd-actions">
      <div class="app-upd-actions-left">
        <button
          v-if="status?.has_staged_overlay || status?.has_previous_overlay"
          type="button"
          class="secondary-button"
          :disabled="busy || checking || applying || rollingBack"
          @click="$emit('rollback')"
        >
          {{ rollingBack ? '回滚中…' : status?.has_previous_overlay ? '回滚到上一版本' : '恢复内置版本' }}
        </button>
      </div>
      <div class="app-upd-actions-right">
        <button
          type="button"
          class="secondary-button"
          :disabled="busy || checking || applying"
          @click="$emit('check')"
        >
          <Icon name="sync" />{{ checking ? '检查中…' : '检查软件更新' }}
        </button>

        <button
          v-if="checkResult?.update_available && checkResult.update_type === 'incremental'"
          type="button"
          class="primary-button"
          :disabled="busy || checking || applying"
          @click="$emit('apply')"
        >
          <Icon name="check" />{{ applying ? '正在下载并校验…' : `拉取增量更新 v${checkResult.latest_version}` }}
        </button>

        <a
          v-else-if="checkResult?.update_available && checkResult.installer_download_url"
          class="primary-button app-upd-link-btn"
          :href="checkResult.installer_download_url"
          target="_blank"
          rel="noopener"
        >
          下载新版安装包
        </a>
      </div>
    </div>
  </div>
</template>

<style scoped>
.app-update-card {
  margin-bottom: 14px;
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
.app-upd-pills {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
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
.sl-save-pill.neutral {
  background: #f1f5f9;
  color: #475569;
  border-color: #cbd5e1;
}
.sl-test-banner {
  margin-bottom: 10px;
  padding: 8px 12px;
  border-radius: 8px;
  font-size: 12.5px;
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
.app-upd-meta-grid {
  display: grid;
  grid-template-columns: minmax(170px, 1fr) minmax(170px, 1fr) minmax(260px, 2fr);
  gap: 10px;
  margin-bottom: 12px;
}
.app-upd-meta-item {
  padding: 10px 12px;
  border-radius: 10px;
  background: #f8faf7;
  border: 1px solid #dde6d8;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.app-upd-meta-item strong {
  font-size: 15px;
  color: var(--green);
}
.app-upd-release-box {
  margin-bottom: 12px;
  padding: 11px 14px;
  border-radius: 10px;
  background: #f5f9f2;
  border: 1px solid #cfe2c8;
}
.app-upd-release-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.app-upd-release-head strong {
  color: var(--green);
  font-size: 13.5px;
}
.app-upd-changelog {
  margin: 8px 0 0;
  padding-left: 18px;
  font-size: 12.5px;
  color: var(--ink);
  line-height: 1.6;
}
.app-upd-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.app-upd-actions-left,
.app-upd-actions-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.app-upd-link-btn {
  text-decoration: none;
  display: inline-flex;
  align-items: center;
}
@media (max-width: 900px) {
  .app-upd-meta-grid {
    grid-template-columns: 1fr;
  }
}
</style>

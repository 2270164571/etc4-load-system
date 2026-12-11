<script setup lang="ts">
import { onBeforeUnmount, onMounted } from 'vue'
import { RouterView } from 'vue-router'
import FeedbackPopup from './components/FeedbackPopup.vue'
import { communityApi } from './api/modules/community'
import { showPopup } from './composables/useFeedbackPopup'

const HEARTBEAT_INTERVAL_MS = 120_000
let heartbeatTimer: ReturnType<typeof setInterval> | undefined

function sendHeartbeat() {
  void communityApi.heartbeat().catch(() => {
    // Heartbeat stays silent on network errors.
  })
}

onMounted(async () => {
  sendHeartbeat()
  heartbeatTimer = setInterval(sendHeartbeat, HEARTBEAT_INTERVAL_MS)

  try {
    const auth = await communityApi.getRemoteAuthStatus(true)
    if (auth.mode === 'remote_http' && auth.remote_configured) {
      if (!auth.has_access_key || auth.expired || auth.verified?.ok === false) {
        const msg =
          auth.verified?.message ||
          (auth.expired
            ? '云端题库访问密钥已过期（30 天有效期），请前往「设置 → 同步通道与匿名统计」重新验证 GitHub 点赞状态。'
            : '尚未获取云端题库访问密钥，请前往「设置 → 同步通道与匿名统计」通过 GitHub 点赞验证获取密钥。')
        void showPopup('warn', '需要验证云端访问密钥', msg)
      }
    }
  } catch {
    // Startup check stays silent on local network errors.
  }
})

onBeforeUnmount(() => {
  if (heartbeatTimer) {
    clearInterval(heartbeatTimer)
    heartbeatTimer = undefined
  }
})
</script>
<template>
  <RouterView />
  <FeedbackPopup />
</template>

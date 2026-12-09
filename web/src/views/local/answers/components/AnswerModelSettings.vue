<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import type { AnswersState } from '../composables/useAnswersPage'
import Icon from '../../../../components/Icon.vue'

const props = defineProps<{ state: AnswersState }>()
const dialog = ref<HTMLDialogElement | null>(null)
function sync() {
  if (props.state.settingsOpen.value && !dialog.value?.open) dialog.value?.showModal()
  else if (!props.state.settingsOpen.value && dialog.value?.open) dialog.value.close()
}
watch(() => props.state.settingsOpen.value, sync)
onMounted(sync)
</script>

<template>
  <dialog
    ref="dialog"
    class="answer-settings-dialog"
    aria-labelledby="answer-model-title"
    @close="state.settingsOpen.value = false"
  >
    <div class="answer-settings-shell">
      <header>
        <div>
          <span class="answer-eyebrow">GENERATION MODEL · READ ONLY</span>
          <h2 id="answer-model-title">答案生成模型</h2>
        </div>
        <button class="icon-button" type="button" aria-label="关闭模型设置" @click="state.settingsOpen.value = false">
          <Icon name="close" />
        </button>
      </header>

      <div class="answer-settings-body">
        <div class="answer-settings-source-tip">
          <span>模型配置以「设置与媒体」页面为准，此处仅提供只读查看与连通性测试。</span>
          <RouterLink class="text-button" to="/settings" @click="state.settingsOpen.value = false">
            前往修改 ↗
          </RouterLink>
        </div>

        <dl v-if="state.settings.value" class="answer-settings-readonly">
          <div>
            <dt>服务类型</dt>
            <dd>{{ state.settings.value.provider === 'ollama' ? '本地 Ollama' : '兼容 Chat Completions 的服务' }}</dd>
          </div>
          <div>
            <dt>服务地址</dt>
            <dd><code>{{ state.settings.value.base_url || '未设置' }}</code></dd>
          </div>
          <div>
            <dt>模型名称</dt>
            <dd><code>{{ state.settings.value.model || '未设置' }}</code></dd>
          </div>
          <div>
            <dt>请求超时</dt>
            <dd>{{ state.settings.value.timeout }} 秒</dd>
          </div>
          <div>
            <dt>API 密钥</dt>
            <dd>{{ state.settings.value.has_key ? '已配置密钥' : '未配置（本地服务一般可留空）' }}</dd>
          </div>
        </dl>
        <p v-else>正在读取模型设置…</p>

        <p class="answer-small-hint">按材料作答、复核，再逐题生成解析。图表作文需在「设置与媒体」中选择支持图片的模型。</p>
      </div>

      <footer>
        <button type="button" class="secondary-button" @click="state.settingsOpen.value = false">关闭</button>
        <button
          type="button"
          class="primary-button"
          :disabled="state.testingSettings.value || !state.settings.value"
          @click="state.testSettings()"
        >
          {{ state.testingSettings.value ? '正在测试…' : '测试连接' }}
        </button>
      </footer>
    </div>
  </dialog>
</template>

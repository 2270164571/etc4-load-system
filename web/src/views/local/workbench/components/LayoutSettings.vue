<script setup lang="ts">
import type { Layout } from '../../../../api/types'
defineProps<{layout:Layout}>()
defineEmits<{reset:[]}>()
const margins=[{key:'margin_top',name:'上'},{key:'margin_bottom',name:'下'},{key:'margin_left',name:'左'},{key:'margin_right',name:'右'}] as const
</script>
<template>
  <div class="layout-settings">
    <div class="filter-heading"><h3>排版设置</h3><button class="text-button" @click="$emit('reset')">恢复默认</button></div>
    <div class="field-grid"><label>纸张<select v-model="layout.paper"><option>A4</option><option>A5</option><option>Letter</option></select></label><label>方向<select v-model="layout.orientation"><option value="portrait">纵向</option><option value="landscape">横向</option></select></label></div>
    <div class="field-label">页边距 <span>cm</span></div><div class="margin-grid"><label v-for="item in margins" :key="item.key">{{item.name}}<input v-model.number="layout[item.key]" type="number" min="0.5" max="6" step="0.1" :aria-label="`${item.name}页边距（厘米）`"></label></div>
    <div class="field-grid"><label>段前 <span>pt</span><input v-model.number="layout.space_before" type="number" min="0" max="36" step="1"></label><label>段后 <span>pt</span><input v-model.number="layout.space_after" type="number" min="0" max="36" step="1"></label><label>行距 <span>倍</span><input v-model.number="layout.line_spacing" type="number" min="1" max="2.5" step="0.1"></label><label>字号 <span>pt</span><input v-model.number="layout.font_size" type="number" min="8" max="20" step="0.5"></label></div>
    <div class="field-grid"><label>中文字体<select v-model="layout.font_chinese"><option>宋体</option><option>微软雅黑</option><option>黑体</option></select></label><label>英文字体<select v-model="layout.font_western"><option>Times New Roman</option><option>Arial</option><option>Calibri</option></select></label></div>
    <label class="checkbox-line"><input v-model="layout.new_page_per_exam" type="checkbox">每套试卷另起一页</label><label class="checkbox-line"><input v-model="layout.new_page_per_part" type="checkbox">不同大题板块另起一页</label>
  </div>
</template>

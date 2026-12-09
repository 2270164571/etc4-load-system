<script setup lang="ts">
import type { Level } from '../../../../api/types'
defineProps<{level:Level;counts:Record<Level,number>;years:number[];selectedYears:number[]}>()
defineEmits<{level:[value:Level];year:[value:number];clear:[]}>()
</script>
<template>
  <aside class="filter-panel">
    <h2>筛选范围</h2><p class="muted small">先选类型，再选年份。</p>
    <div class="level-switch" role="group" aria-label="试卷类型">
      <button :class="{active:level==='cet4'}" :aria-pressed="level==='cet4'" @click="$emit('level','cet4')">四级<span>{{counts.cet4}} 套</span></button>
      <button :class="{active:level==='cet6'}" :aria-pressed="level==='cet6'" @click="$emit('level','cet6')">六级<span>{{counts.cet6}} 套</span></button>
    </div>
    <div class="filter-heading"><h3>年份</h3><button class="text-button" @click="$emit('clear')">全部年份</button></div>
    <p class="small muted">支持多选 · 未勾选时显示全部</p>
    <div class="year-list"><label v-for="year in years" :key="year" class="year-option" :class="{selected:selectedYears.includes(year)}"><input type="checkbox" :aria-label="String(year)" :checked="selectedYears.includes(year)" @change="$emit('year',year)"><span>{{year}}</span><span class="year-mark">YEAR</span></label></div>
    <div class="source-note"><span class="note-title">关于资料</span><p>目录来自项目内的原始试卷。板块缺失或识别异常会在导出前提示。</p></div>
  </aside>
</template>

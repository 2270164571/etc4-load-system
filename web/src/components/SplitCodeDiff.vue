<script setup lang="ts">
import { computed, ref } from 'vue'
import { buildSplitDiff } from '../utils/splitDiff'

const props = withDefaults(defineProps<{
  before: unknown
  after: unknown
  leftLabel?: string
  rightLabel?: string
}>(), {
  leftLabel: '官方基线',
  rightLabel: '本地修改',
})

const showAll = ref(false)
const diff = computed(() => buildSplitDiff(props.before, props.after, { contextLines: 3, showAll: showAll.value }))
</script>

<template>
  <div class="split-diff">
    <div class="split-diff-toolbar">
      <div class="split-diff-sides">
        <span class="split-diff-side-tag is-left">{{ leftLabel }}</span>
        <span class="split-diff-side-tag is-right">{{ rightLabel }}</span>
      </div>
      <div class="split-diff-stats">
        <span class="split-stat-del">-{{ diff.removedCount }}</span>
        <span class="split-stat-add">+{{ diff.addedCount }}</span>
        <button type="button" class="split-diff-toggle" @click="showAll = !showAll">
          {{ showAll ? '仅看差异上下文' : '展开全部行' }}
        </button>
      </div>
    </div>

    <div class="split-diff-scroll">
      <table class="split-diff-table">
        <colgroup>
          <col class="col-ln" />
          <col class="col-sign" />
          <col class="col-code" />
          <col class="col-ln" />
          <col class="col-sign" />
          <col class="col-code" />
        </colgroup>
        <tbody>
          <template v-for="(row, idx) in diff.rows" :key="idx">
            <tr v-if="row.type === 'hunk'" class="split-diff-hunk">
              <td colspan="6">
                <button type="button" class="split-hunk-btn" @click="showAll = true">
                  ⋯ 展开未修改的 {{ row.hiddenCount }} 行 ⋯
                </button>
              </td>
            </tr>
            <tr v-else class="split-diff-row">
              <td class="sd-ln" :class="`is-${row.leftKind}`">{{ row.leftNum ?? '' }}</td>
              <td class="sd-sign" :class="`is-${row.leftKind}`">{{ row.leftKind === 'del' ? '-' : '' }}</td>
              <td class="sd-code" :class="`is-${row.leftKind}`"><pre>{{ row.leftText }}</pre></td>
              <td class="sd-ln sd-divider" :class="`is-${row.rightKind}`">{{ row.rightNum ?? '' }}</td>
              <td class="sd-sign" :class="`is-${row.rightKind}`">{{ row.rightKind === 'add' ? '+' : '' }}</td>
              <td class="sd-code" :class="`is-${row.rightKind}`"><pre>{{ row.rightText }}</pre></td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
  </div>
</template>

<style scoped>
.split-diff {
  border: 1px solid var(--line);
  border-radius: 8px;
  overflow: hidden;
  background: #fff;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.split-diff-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 10px;
  background: #f5f6f0;
  border-bottom: 1px solid var(--line);
  font-size: 12px;
}
.split-diff-sides {
  display: flex;
  align-items: center;
  gap: 10px;
}
.split-diff-side-tag {
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 4px;
}
.split-diff-side-tag.is-left {
  background: #fdeeee;
  color: #842029;
}
.split-diff-side-tag.is-right {
  background: #eaf6ee;
  color: #18573b;
}
.split-diff-stats {
  display: flex;
  align-items: center;
  gap: 8px;
  font-family: Consolas, 'Courier New', monospace;
}
.split-stat-del {
  color: #a12c2c;
  font-weight: 700;
}
.split-stat-add {
  color: #1f5c43;
  font-weight: 700;
}
.split-diff-toggle {
  border: 1px solid #cfd6c6;
  background: #fff;
  color: var(--ink);
  border-radius: 6px;
  padding: 2px 8px;
  font-size: 11.5px;
  cursor: pointer;
}
.split-diff-toggle:hover {
  border-color: var(--green);
  color: var(--green);
}
.split-diff-scroll {
  flex: 1;
  min-height: 0;
  max-height: 440px;
  overflow: auto;
}
.split-diff-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  font-family: Consolas, 'Courier New', monospace;
  font-size: 12px;
  line-height: 1.5;
}
.col-ln { width: 42px; }
.col-sign { width: 18px; }
.col-code { width: calc(50% - 60px); }
.sd-ln {
  text-align: right;
  padding: 1px 6px;
  color: #8b9487;
  user-select: none;
  vertical-align: top;
  background: #fafaf6;
}
.sd-sign {
  text-align: center;
  padding: 1px 0;
  user-select: none;
  font-weight: 700;
  vertical-align: top;
}
.sd-code {
  padding: 1px 8px 1px 4px;
  vertical-align: top;
  overflow-x: auto;
}
.sd-code pre {
  margin: 0;
  font-family: inherit;
  white-space: pre-wrap;
  word-break: break-word;
}
.sd-divider {
  border-left: 1px solid var(--line);
}
.sd-ln.is-del, .sd-sign.is-del {
  background: #f9dbdb;
  color: #842029;
}
.sd-code.is-del {
  background: #fdf0f0;
  color: #5c161c;
}
.sd-ln.is-add, .sd-sign.is-add {
  background: #d5eedc;
  color: #18573b;
}
.sd-code.is-add {
  background: #eef9f1;
  color: #13422c;
}
.sd-ln.is-empty, .sd-sign.is-empty, .sd-code.is-empty {
  background: #f3f4ef;
}
.split-diff-hunk td {
  background: #f1f4ec;
  border-top: 1px dashed var(--line);
  border-bottom: 1px dashed var(--line);
  text-align: center;
  padding: 3px 0;
}
.split-hunk-btn {
  border: 0;
  background: transparent;
  color: #4d5f56;
  font-size: 11.5px;
  cursor: pointer;
}
.split-hunk-btn:hover {
  color: var(--green);
}
</style>

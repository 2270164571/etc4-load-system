export type DiffSideKind = 'context' | 'del' | 'add' | 'empty'

export interface SplitDiffRow {
  type: 'row' | 'hunk'
  leftNum: number | null
  leftText: string
  leftKind: DiffSideKind
  rightNum: number | null
  rightText: string
  rightKind: DiffSideKind
  hiddenCount?: number
  hunkIndex?: number
}

export interface SplitDiffResult {
  rows: SplitDiffRow[]
  addedCount: number
  removedCount: number
}

export function formatDiffSource(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value
  return JSON.stringify(value, null, 2)
}

interface RawOp {
  kind: 'equal' | 'del' | 'add'
  leftNum: number | null
  rightNum: number | null
  text: string
}

function lcsOps(a: string[], b: string[], aOffset: number, bOffset: number): RawOp[] {
  const m = a.length
  const n = b.length
  if (m === 0 && n === 0) return []
  if (m === 0) {
    return b.map((text, idx) => ({ kind: 'add', leftNum: null, rightNum: bOffset + idx + 1, text }))
  }
  if (n === 0) {
    return a.map((text, idx) => ({ kind: 'del', leftNum: aOffset + idx + 1, rightNum: null, text }))
  }

  // Fallback linear diff if the changed middle block is huge
  if (m * n > 240_000) {
    const out: RawOp[] = []
    for (let i = 0; i < m; i++) out.push({ kind: 'del', leftNum: aOffset + i + 1, rightNum: null, text: a[i] })
    for (let j = 0; j < n; j++) out.push({ kind: 'add', leftNum: null, rightNum: bOffset + j + 1, text: b[j] })
    return out
  }

  const dp = new Uint32Array((m + 1) * (n + 1))
  const cols = n + 1
  for (let i = m - 1; i >= 0; i--) {
    const rowBase = i * cols
    const nextBase = (i + 1) * cols
    for (let j = n - 1; j >= 0; j--) {
      if (a[i] === b[j]) {
        dp[rowBase + j] = dp[nextBase + j + 1] + 1
      } else {
        const down = dp[nextBase + j]
        const right = dp[rowBase + j + 1]
        dp[rowBase + j] = down >= right ? down : right
      }
    }
  }

  const out: RawOp[] = []
  let i = 0
  let j = 0
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      out.push({ kind: 'equal', leftNum: aOffset + i + 1, rightNum: bOffset + j + 1, text: a[i] })
      i++
      j++
    } else if (dp[(i + 1) * cols + j] >= dp[i * cols + (j + 1)]) {
      out.push({ kind: 'del', leftNum: aOffset + i + 1, rightNum: null, text: a[i] })
      i++
    } else {
      out.push({ kind: 'add', leftNum: null, rightNum: bOffset + j + 1, text: b[j] })
      j++
    }
  }
  while (i < m) {
    out.push({ kind: 'del', leftNum: aOffset + i + 1, rightNum: null, text: a[i] })
    i++
  }
  while (j < n) {
    out.push({ kind: 'add', leftNum: null, rightNum: bOffset + j + 1, text: b[j] })
    j++
  }
  return out
}

export function buildSplitDiff(
  beforeVal: unknown,
  afterVal: unknown,
  options: { contextLines?: number; showAll?: boolean } = {},
): SplitDiffResult {
  const beforeLines = formatDiffSource(beforeVal).split('\n')
  const afterLines = formatDiffSource(afterVal).split('\n')

  let prefix = 0
  while (prefix < beforeLines.length && prefix < afterLines.length && beforeLines[prefix] === afterLines[prefix]) {
    prefix++
  }
  let suffix = 0
  while (
    suffix < beforeLines.length - prefix &&
    suffix < afterLines.length - prefix &&
    beforeLines[beforeLines.length - 1 - suffix] === afterLines[afterLines.length - 1 - suffix]
  ) {
    suffix++
  }

  const ops: RawOp[] = []
  for (let i = 0; i < prefix; i++) {
    ops.push({ kind: 'equal', leftNum: i + 1, rightNum: i + 1, text: beforeLines[i] })
  }
  ops.push(
    ...lcsOps(
      beforeLines.slice(prefix, beforeLines.length - suffix),
      afterLines.slice(prefix, afterLines.length - suffix),
      prefix,
      prefix,
    ),
  )
  const bTailStart = beforeLines.length - suffix
  const aTailStart = afterLines.length - suffix
  for (let k = 0; k < suffix; k++) {
    ops.push({
      kind: 'equal',
      leftNum: bTailStart + k + 1,
      rightNum: aTailStart + k + 1,
      text: beforeLines[bTailStart + k],
    })
  }

  const allRows: SplitDiffRow[] = []
  let addedCount = 0
  let removedCount = 0
  let idx = 0
  while (idx < ops.length) {
    if (ops[idx].kind === 'equal') {
      allRows.push({
        type: 'row',
        leftNum: ops[idx].leftNum,
        leftText: ops[idx].text,
        leftKind: 'context',
        rightNum: ops[idx].rightNum,
        rightText: ops[idx].text,
        rightKind: 'context',
      })
      idx++
      continue
    }

    const dels: RawOp[] = []
    const adds: RawOp[] = []
    while (idx < ops.length && ops[idx].kind !== 'equal') {
      if (ops[idx].kind === 'del') {
        dels.push(ops[idx])
        removedCount++
      } else {
        adds.push(ops[idx])
        addedCount++
      }
      idx++
    }
    const pairLen = Math.max(dels.length, adds.length)
    for (let k = 0; k < pairLen; k++) {
      const d = dels[k]
      const a = adds[k]
      allRows.push({
        type: 'row',
        leftNum: d ? d.leftNum : null,
        leftText: d ? d.text : '',
        leftKind: d ? 'del' : 'empty',
        rightNum: a ? a.rightNum : null,
        rightText: a ? a.text : '',
        rightKind: a ? 'add' : 'empty',
      })
    }
  }

  if (options.showAll) {
    return { rows: allRows, addedCount, removedCount }
  }

  const ctx = options.contextLines ?? 3
  const keep = new Uint8Array(allRows.length)
  for (let r = 0; r < allRows.length; r++) {
    const row = allRows[r]
    if (row.leftKind !== 'context' || row.rightKind !== 'context') {
      const start = Math.max(0, r - ctx)
      const end = Math.min(allRows.length - 1, r + ctx)
      for (let k = start; k <= end; k++) keep[k] = 1
    }
  }

  const folded: SplitDiffRow[] = []
  let r = 0
  let hunkIdx = 0
  while (r < allRows.length) {
    if (keep[r]) {
      folded.push(allRows[r])
      r++
      continue
    }
    let end = r
    while (end < allRows.length && !keep[end]) end++
    const hiddenCount = end - r
    if (hiddenCount <= 2) {
      for (let k = r; k < end; k++) folded.push(allRows[k])
    } else {
      folded.push({
        type: 'hunk',
        leftNum: null,
        leftText: '',
        leftKind: 'context',
        rightNum: null,
        rightText: '',
        rightKind: 'context',
        hiddenCount,
        hunkIndex: hunkIdx++,
      })
    }
    r = end
  }

  return { rows: folded, addedCount, removedCount }
}

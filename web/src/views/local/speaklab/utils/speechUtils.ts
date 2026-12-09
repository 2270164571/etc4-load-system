import type {
  SentenceScoreReport,
  SpeechDocument,
  SpeechSentence,
  WordDiffItem,
  WordLookupResult,
} from '../types'

const ABBREVIATIONS = new Set([
  'mr', 'mrs', 'ms', 'dr', 'prof', 'sr', 'jr', 'st', 'vs', 'etc', 'eg', 'ie',
  'inc', 'ltd', 'co', 'corp', 'dept', 'est', 'approx', 'vol', 'no', 'fig',
  'jan', 'feb', 'mar', 'apr', 'jun', 'jul', 'aug', 'sep', 'sept', 'oct', 'nov', 'dec',
])

const DOTTED_ABBR_RE = /\b(?:p\.m\.|a\.m\.|e\.g\.|i\.e\.|u\.s\.|u\.k\.|ph\.d\.)/gi

/**
 * Split English text into practice-friendly sentences while preserving abbreviations,
 * quoted spans, ellipses, and falling back to comma splitting on overly long clauses.
 */
export function splitEnglishSentences(rawText: string): string[] {
  const cleaned = rawText.replace(/\r\n/g, '\n').trim()
  if (!cleaned) return []

  // Protect dotted abbreviations like p.m., a.m., e.g., U.S.
  const placeholders: string[] = []
  const terminalAbbrIndices = new Set<number>()
  let masked = cleaned.replace(DOTTED_ABBR_RE, (m) => {
    const idx = placeholders.length
    placeholders.push(m)
    if (/^(?:p\.m\.|a\.m\.|u\.s\.|u\.k\.|ph\.d\.)$/i.test(m)) {
      terminalAbbrIndices.add(idx)
    }
    return `__ABBR_${idx}__`
  })

  // Protect title/common abbreviations followed by a period
  masked = masked.replace(/\b([A-Za-z]{1,5})\./g, (full, word: string) => {
    if (ABBREVIATIONS.has(word.toLowerCase())) {
      const idx = placeholders.length
      placeholders.push(full)
      if (/^(?:etc|jr|sr|inc|ltd)$/i.test(word)) {
        terminalAbbrIndices.add(idx)
      }
      return `__ABBR_${idx}__`
    }
    return full
  })

  // Protect decimal numbers like 3.14 or 0.7
  masked = masked.replace(/\b(\d+)\.(\d+)\b/g, (full) => {
    const idx = placeholders.length
    placeholders.push(full)
    return `__ABBR_${idx}__`
  })

  for (const idx of terminalAbbrIndices) {
    const token = `__ABBR_${idx}__`
    masked = masked.replace(new RegExp(`(${token})(?=(?:\\s+[A-Z"“]|[A-Z](?!\\.)))`, 'g'), '$1\n')
  }

  const rawSentences: string[] = []
  let current = ''
  let quoteChar: '"' | "'" | null = null

  for (let i = 0; i < masked.length; i++) {
    const ch = masked[i]
    const next = masked[i + 1] ?? ''
    current += ch

    if (ch === '"' || ch === '“' || ch === '”') {
      quoteChar = quoteChar ? null : '"'
    }

    if (ch === '\n') {
      const trimmed = current.trim()
      if (trimmed) rawSentences.push(trimmed)
      current = ''
      quoteChar = null
      continue
    }

    // Ellipsis ...
    if (ch === '.' && masked.slice(i, i + 3) === '...') {
      current += '..'
      i += 2
      if (!quoteChar && (masked[i + 1] === ' ' || i + 1 >= masked.length)) {
        const trimmed = current.trim()
        if (trimmed) rawSentences.push(trimmed)
        current = ''
      }
      continue
    }

    if (!quoteChar && (ch === '.' || ch === '?' || ch === '!')) {
      const afterQuote = next === '"' || next === '”' || next === "'"
      if (afterQuote) {
        current += next
        i += 1
      }
      const nextAfter = masked[i + 1] ?? ''
      const nextAfter2 = masked[i + 2] ?? ''
      const isAcronymPart =
        ch === '.' &&
        current.length >= 2 &&
        /[A-Za-z]/.test(current[current.length - 2]) &&
        /[A-Za-z]/.test(nextAfter) &&
        nextAfter2 === '.'
      const missingSpaceBreak =
        ((ch === '?' || ch === '!') && /[A-Za-z]/.test(nextAfter)) ||
        (ch === '.' && /[A-Z]/.test(nextAfter) && !isAcronymPart)
      if (!nextAfter || /\s/.test(nextAfter) || missingSpaceBreak) {
        const trimmed = current.trim()
        if (trimmed) rawSentences.push(trimmed)
        current = ''
      }
    }
  }
  if (current.trim()) rawSentences.push(current.trim())

  // Restore placeholders & split overly long unpunctuated clauses by comma
  const finalList: string[] = []
  for (const item of rawSentences) {
    const restored = item.replace(/__ABBR_(\d+)__/g, (_, n: string) => placeholders[Number(n)] ?? '')
    const words = restored.split(/\s+/).filter(Boolean)
    if (words.length > 34 && restored.includes(',')) {
      const parts = restored.split(/(?<=,)\s+/)
      let buf = ''
      for (const p of parts) {
        const candidate = buf ? `${buf} ${p}` : p
        if (candidate.split(/\s+/).length > 24 && buf) {
          finalList.push(buf.trim())
          buf = p
        } else {
          buf = candidate
        }
      }
      if (buf.trim()) finalList.push(buf.trim())
    } else {
      finalList.push(restored)
    }
  }

  return finalList.filter(Boolean)
}

/**
 * Parse pasted text (either pure English or alternating English/Chinese lines).
 */
export function parseImportedText(rawText: string): Array<{ en: string; zh: string }> {
  const lines = rawText.replace(/\r\n/g, '\n').split('\n').map((l) => l.trim()).filter(Boolean)
  const hasChinese = (s: string) => /[\u4e00-\u9fa5]/.test(s)

  // Detect alternating EN/ZH pairs
  if (lines.length >= 2 && !hasChinese(lines[0]) && hasChinese(lines[1])) {
    const pairs: Array<{ en: string; zh: string }> = []
    for (let i = 0; i < lines.length; i++) {
      const enLine = lines[i]
      const zhLine = lines[i + 1] && hasChinese(lines[i + 1]) ? lines[++i] : ''
      const splitEn = splitEnglishSentences(enLine)
      if (splitEn.length <= 1) {
        pairs.push({ en: enLine, zh: zhLine })
      } else {
        splitEn.forEach((s, idx) => pairs.push({ en: s, zh: idx === 0 ? zhLine : '' }))
      }
    }
    return pairs
  }

  return splitEnglishSentences(rawText).map((en) => ({
    en,
    zh: '（待接入后端翻译，可点击「微调」手动补充译文）',
  }))
}

export function normalizeWord(token: string): string {
  return token
    .toLowerCase()
    .replace(/^[^a-z0-9']+|[^a-z0-9']+$/g, '')
    .replace(/'s$/, '')
}

function splitJoinedWordChunk(chunk: string): string[] {
  if (!chunk || /^\s+$/.test(chunk)) return [chunk]
  const abbrs: string[] = []
  let masked = chunk.replace(DOTTED_ABBR_RE, (m) => {
    const idx = abbrs.length
    abbrs.push(m)
    return `__WABBR_${idx}__`
  })
  masked = masked
    .replace(/(__WABBR_\d+__)(?=[A-Z])/g, '$1\u0000')
    .replace(/([A-Za-z0-9][.,!?;:/]+)(?=[A-Z])/g, '$1\u0000')
    .replace(/([A-Za-z0-9][,!?;:/]+)(?=[a-z])/g, '$1\u0000')
    .replace(/([!?]+)(?=[A-Za-z])/g, '$1\u0000')
  return masked
    .split('\u0000')
    .filter(Boolean)
    .map((part) => part.replace(/__WABBR_(\d+)__/g, (_, n: string) => abbrs[Number(n)] ?? ''))
}

export function tokenizeSentenceWords(sentence: string): Array<{ raw: string; clean: string; clickable: boolean }> {
  const rawChunks = sentence.split(/(\s+)/)
  const tokens: string[] = []
  for (const chunk of rawChunks) {
    if (!chunk) continue
    if (/^\s+$/.test(chunk)) {
      tokens.push(chunk)
    } else {
      tokens.push(...splitJoinedWordChunk(chunk))
    }
  }
  const result: Array<{ raw: string; clean: string; clickable: boolean }> = []
  for (const raw of tokens) {
    if (/^\s+$/.test(raw)) {
      result.push({ raw, clean: '', clickable: false })
      continue
    }
    const match = raw.match(/^([^A-Za-z0-9]*)(.*?)([^A-Za-z0-9]*)$/)
    const leading = match?.[1] ?? ''
    const core = match?.[2] ?? raw
    const trailing = match?.[3] ?? ''
    const clickable = /[A-Za-z]/.test(core)

    if (!clickable) {
      result.push({ raw, clean: core, clickable: false })
      continue
    }
    if (leading) {
      result.push({ raw: leading, clean: '', clickable: false })
    }
    result.push({ raw: core, clean: core, clickable: true })
    if (trailing) {
      result.push({ raw: trailing, clean: '', clickable: false })
    }
  }
  return result
}

export function evaluateSpeechLocally(
  referenceEn: string,
  transcript: string,
  avgRms: number,
  pauseCount: number,
  durationSec: number,
): SentenceScoreReport {
  const refWords = referenceEn
    .split(/\s+/)
    .map((w) => ({ raw: w, norm: normalizeWord(w) }))
    .filter((w) => w.norm.length > 0)

  const hypWords = transcript
    .split(/\s+/)
    .map((w) => normalizeWord(w))
    .filter(Boolean)

  const isSilent = avgRms < 0.012
  if (hypWords.length === 0 || isSilent) {
    return {
      total: 0,
      accuracy: 0,
      fluency: 0,
      volume: isSilent ? 0 : 35,
      transcript,
      advice: isSilent
        ? '未检测到有效语音输入，请靠近麦克风并大声朗读后重试。'
        : '未识别到有效英文朗读内容，请清晰朗读后重试。',
      wordDiffs: refWords.map((w, i) => ({
        index: i,
        text: w.raw,
        normalized: w.norm,
        status: 'missed' as const,
      })),
      timestamp: Date.now(),
    }
  }

  // Simple greedy/LCS-style alignment for word diff
  const wordDiffs: WordDiffItem[] = []
  let hypIdx = 0
  let matched = 0

  for (let i = 0; i < refWords.length; i++) {
    const target = refWords[i].norm
    if (hypIdx < hypWords.length && hypWords[hypIdx] === target) {
      wordDiffs.push({ index: i, text: refWords[i].raw, normalized: target, status: 'ok' })
      matched++
      hypIdx++
    } else {
      // Look ahead 2 tokens in hypothesis for missed word
      const lookahead = hypWords.slice(hypIdx, hypIdx + 3).indexOf(target)
      if (lookahead > 0) {
        wordDiffs.push({ index: i, text: refWords[i].raw, normalized: target, status: 'ok' })
        matched++
        hypIdx += lookahead + 1
      } else if (hypIdx < hypWords.length) {
        // Check if next ref word matches current hyp (meaning current ref was missed)
        const nextRef = refWords[i + 1]?.norm
        if (nextRef && hypWords[hypIdx] === nextRef) {
          wordDiffs.push({ index: i, text: refWords[i].raw, normalized: target, status: 'missed' })
        } else {
          wordDiffs.push({ index: i, text: refWords[i].raw, normalized: target, status: 'misread' })
          hypIdx++
        }
      } else {
        wordDiffs.push({ index: i, text: refWords[i].raw, normalized: target, status: 'missed' })
      }
    }
  }

  const accuracy = refWords.length ? Math.round((matched / refWords.length) * 100) : 0
  const wpm = durationSec > 0.4 ? (hypWords.length / durationSec) * 60 : 120
  let fluency = 92
  if (pauseCount > 2) fluency -= (pauseCount - 2) * 8
  if (wpm < 85) fluency -= 12
  if (wpm > 185) fluency -= 10
  fluency = Math.max(40, Math.min(100, Math.round(fluency)))

  // avgRms in [0..1]
  let volume = 88
  if (avgRms < 0.03) volume = 48
  else if (avgRms < 0.07) volume = 72
  else if (avgRms > 0.45) volume = 82
  else volume = Math.min(98, Math.round(78 + avgRms * 60))

  const total = Math.round(accuracy * 0.55 + fluency * 0.3 + volume * 0.15)

  const missedList = wordDiffs.filter((w) => w.status === 'missed').map((w) => w.normalized)
  const misreadList = wordDiffs.filter((w) => w.status === 'misread').map((w) => w.normalized)
  const tips: string[] = []
  if (missedList.length) tips.push(`漏读了 ${missedList.slice(0, 3).join('、')}`)
  if (misreadList.length) tips.push(`需注意 ${misreadList.slice(0, 3).join('、')} 的发音`)
  if (wpm > 180) tips.push('整体语速偏快，可尝试 0.7× 慢读跟练')
  else if (wpm < 85) tips.push('语速偏慢，注意意群连贯')
  if (pauseCount > 2) tips.push('句中停顿略多，建议先听两遍再跟读')
  if (volume < 65) tips.push('麦克风音量偏小，可适当靠近收音设备')
  if (!tips.length) tips.push('发音清晰自然，节奏与音量都保持得很好！')

  return {
    total,
    accuracy,
    fluency,
    volume,
    transcript,
    advice: tips.join('；') + '。',
    wordDiffs,
    timestamp: Date.now(),
  }
}

const MINI_DICT: Record<string, WordLookupResult> = {
  predict: {
    word: 'predict',
    lemma: 'predict',
    ipa: '/prɪˈdɪkt/',
    definitions: [
      { pos: 'v.', meaning: '预测，预言，预报', isContextual: true },
      { pos: 'v.', meaning: '预料，估计' },
    ],
  },
  future: {
    word: 'future',
    lemma: 'future',
    ipa: '/ˈfjuːtʃər/',
    definitions: [
      { pos: 'n.', meaning: '未来，将来；前景', isContextual: true },
      { pos: 'adj.', meaning: '将来的，未来的' },
    ],
  },
  create: {
    word: 'create',
    lemma: 'create',
    ipa: '/kriˈeɪt/',
    definitions: [
      { pos: 'v.', meaning: '创造，创建，塑造', isContextual: true },
      { pos: 'v.', meaning: '引起，产生' },
    ],
  },
  confidence: {
    word: 'confidence',
    lemma: 'confidence',
    ipa: '/ˈkɒnfɪdəns/',
    definitions: [
      { pos: 'n.', meaning: '自信，信心；信任', isContextual: true },
      { pos: 'n.', meaning: '机密，秘密' },
    ],
  },
  opportunity: {
    word: 'opportunity',
    lemma: 'opportunity',
    ipa: '/ˌɒpəˈtjuːnəti/',
    definitions: [
      { pos: 'n.', meaning: '机会，时机', isContextual: true },
    ],
  },
  perspective: {
    word: 'perspective',
    lemma: 'perspective',
    ipa: '/pəˈspektɪv/',
    definitions: [
      { pos: 'n.', meaning: '视角，观点，洞察力', isContextual: true },
      { pos: 'n.', meaning: '透视画法' },
    ],
  },
  articulate: {
    word: 'articulate',
    lemma: 'articulate',
    ipa: '/ɑːˈtɪkjuleɪt/',
    definitions: [
      { pos: 'v.', meaning: '清晰地表达，清楚地说出', isContextual: true },
      { pos: 'adj.', meaning: '口齿伶俐的，善于表达的' },
    ],
  },
  resilience: {
    word: 'resilience',
    lemma: 'resilience',
    ipa: '/rɪˈzɪliəns/',
    definitions: [
      { pos: 'n.', meaning: '韧性，复原力，适应力', isContextual: true },
    ],
  },
  passion: {
    word: 'passion',
    lemma: 'passion',
    ipa: '/ˈpæʃn/',
    definitions: [
      { pos: 'n.', meaning: '热情，热爱，激情', isContextual: true },
    ],
  },
  consistent: {
    word: 'consistent',
    lemma: 'consistent',
    ipa: '/kənˈsɪstənt/',
    definitions: [
      { pos: 'adj.', meaning: '一贯的，持续的，稳定的', isContextual: true },
    ],
  },
}

export function lookupWordLocally(rawWord: string): WordLookupResult {
  const clean = rawWord.replace(/^[^A-Za-z'-]+|[^A-Za-z'-]+$/g, '')
  const lower = clean.toLowerCase()
  const lemma = lower
    .replace(/ies$/, 'y')
    .replace(/(ed|ing|es|s)$/, (m) => (m === 'es' && lower.length > 4 ? '' : ''))

  const hit = MINI_DICT[lower] || MINI_DICT[lemma]
  if (hit) {
    return { ...hit, word: clean }
  }
  return {
    word: clean,
    lemma: lower,
    ipa: `/${lower}/`,
    definitions: [
      { pos: '词条', meaning: '当前为前端预览模式，接入后端词典后将显示完整音标与语境释义', isContextual: true },
    ],
  }
}

export function createSampleSpeeches(): SpeechDocument[] {
  const mkSentence = (id: string, en: string, zh: string, bestScore: number | null = null, attempts = 0): SpeechSentence => ({
    id,
    en,
    zh,
    bestScore,
    attempts,
    hasSavedAudio: false,
  })

  return [
    {
      id: 'sample-interview',
      title: '英文面试自我介绍（经典模板）',
      createdAt: Date.now() - 86400000,
      updatedAt: Date.now() - 3600000,
      sentences: [
        mkSentence('s1', 'Good morning, everyone, and thank you for giving me this opportunity.', '大家早上好，感谢给我这次面试机会。'),
        mkSentence('s2', 'My name is Alex, and I am graduating with a degree in Computer Science.', '我叫 Alex，即将毕业于计算机科学专业。'),
        mkSentence('s3', 'Over the past three years, I have focused on building practical software tools.', '过去三年里，我一直专注于开发实用的软件工具。'),
        mkSentence('s4', 'What excites me most is turning complex problems into simple, human-friendly workflows.', '最让我兴奋的是把复杂问题转化为简洁、人性化的工作流。'),
        mkSentence('s5', 'I believe consistent practice and clear communication are the keys to great teamwork.', '我相信持续的练习与清晰的沟通是优秀团队合作的关键。'),
        mkSentence('s6', 'I look forward to bringing both my technical skills and my passion to your team.', '期待能把我的技术能力与热情带入贵团队。'),
      ],
    },
    {
      id: 'sample-keynote',
      title: '英文演讲：The Power of Small Steps',
      createdAt: Date.now() - 172800000,
      updatedAt: Date.now() - 7200000,
      sentences: [
        mkSentence('k1', 'The best way to predict the future is to create it.', '预测未来最好的方法，就是亲手创造它。'),
        mkSentence('k2', 'Many people wait for a dramatic moment of inspiration before they begin.', '许多人在开始之前，总在等待一个戏剧性的灵感时刻。'),
        mkSentence('k3', 'Yet real progress rarely arrives all at once.', '然而，真正的进步很少会一蹴而就。'),
        mkSentence('k4', 'It is shaped by quiet, consistent effort repeated day after day.', '它是由日复一日、安静而坚定的努力塑造出来的。'),
        mkSentence('k5', 'When you articulate your ideas clearly, you also sharpen your perspective.', '当你清晰地表达想法时，你也在打磨自己的洞察力。'),
        mkSentence('k6', 'Start small, stay curious, and let resilience carry you forward.', '从小处着手，保持好奇，让韧性带你不断前行。'),
      ],
    },
  ]
}

let cachedLocalEnglishVoice: SpeechSynthesisVoice | null | undefined

function pickLocalEnglishVoice(): SpeechSynthesisVoice | null {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) return null
  const voices = window.speechSynthesis.getVoices()
  if (!voices.length) return null
  const localEn = voices.filter((v) => v.localService && v.lang.toLowerCase().startsWith('en'))
  const preferred =
    localEn.find((v) => v.lang.toLowerCase() === 'en-us') ||
    localEn[0] ||
    voices.find((v) => v.lang.toLowerCase() === 'en-us') ||
    voices.find((v) => v.lang.toLowerCase().startsWith('en')) ||
    null
  cachedLocalEnglishVoice = preferred
  return preferred
}

let activeFastTimer: number | null = null
let activeFastSeq = 0
let activeFastUtterance: SpeechSynthesisUtterance | null = null

export function speakEnglishFast(
  text: string,
  opts?: { rate?: number; onEnd?: () => void },
): void {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
    opts?.onEnd?.()
    return
  }
  const synth = window.speechSynthesis
  const seq = ++activeFastSeq
  if (activeFastTimer !== null) {
    window.clearTimeout(activeFastTimer)
    activeFastTimer = null
  }
  const hadActive = synth.speaking || synth.pending
  synth.cancel()
  if (synth.paused) {
    synth.resume()
  }

  const doSpeak = () => {
    if (seq !== activeFastSeq) return
    const utter = new SpeechSynthesisUtterance(text)
    activeFastUtterance = utter
    const voice = cachedLocalEnglishVoice !== undefined ? cachedLocalEnglishVoice : pickLocalEnglishVoice()
    if (voice) {
      utter.voice = voice
      utter.lang = voice.lang
    } else {
      utter.lang = 'en-US'
    }
    utter.rate = opts?.rate ?? 0.96
    utter.onend = () => {
      if (activeFastUtterance === utter) activeFastUtterance = null
      if (seq === activeFastSeq) opts?.onEnd?.()
    }
    utter.onerror = () => {
      if (activeFastUtterance === utter) activeFastUtterance = null
      if (seq === activeFastSeq) opts?.onEnd?.()
    }
    synth.speak(utter)
  }

  // Chromium/Edge on Windows can drop an utterance if speak() is called synchronously right after cancel().
  if (hadActive) {
    activeFastTimer = window.setTimeout(() => {
      activeFastTimer = null
      doSpeak()
    }, 35)
  } else {
    doSpeak()
  }
}

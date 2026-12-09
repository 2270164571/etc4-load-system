/** Unified browser localStorage helper with safe fallback, key cleanup, and LRU eviction. */

const LISTENING_PROGRESS_PREFIX = 'listening-progress:'
const MAX_LISTENING_PROGRESS_KEYS = 50
const WRITING_BILINGUAL_PREFIX = 'cet_writing_bilingual_'

export function readStorageText(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

export function writeStorageText(key: string, value: string): void {
  try {
    localStorage.setItem(key, value)
  } catch {
    // Ignore storage quota or private-mode errors
  }
}

export function removeStorageKey(key: string): void {
  try {
    localStorage.removeItem(key)
  } catch {
    // Ignore storage access errors
  }
}

export function readStorageJson<T>(key: string): T | null {
  const raw = readStorageText(key)
  if (!raw) return null
  try {
    return JSON.parse(raw) as T
  } catch {
    return null
  }
}

export function writeStorageJson(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    // Ignore storage quota or private-mode errors
  }
}

export function removePracticeBilingualDraft(attemptId: string): void {
  if (!attemptId) return
  removeStorageKey(`${WRITING_BILINGUAL_PREFIX}${attemptId}`)
}

export function writeListeningProgress(progressKey: string, seconds: number): void {
  writeStorageText(progressKey, String(seconds))
  try {
    const keys: string[] = []
    for (let i = 0; i < localStorage.length; i += 1) {
      const k = localStorage.key(i)
      if (k && k.startsWith(LISTENING_PROGRESS_PREFIX) && k !== progressKey) {
        keys.push(k)
      }
    }
    if (keys.length >= MAX_LISTENING_PROGRESS_KEYS) {
      const overflow = keys.length - MAX_LISTENING_PROGRESS_KEYS + 1
      for (let i = 0; i < overflow; i += 1) {
        localStorage.removeItem(keys[i])
      }
    }
  } catch {
    // Ignore cleanup errors
  }
}

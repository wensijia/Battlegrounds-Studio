/**
 * Recent paths and last directory for the local file picker, persisted in
 * localStorage. Best-effort only: unavailable storage never breaks browsing.
 */
export interface PickerHistoryEntry {
  path: string
  kind: 'file' | 'dir'
  usedAt: number
}

export const MAX_HISTORY_ENTRIES = 10

const HISTORY_KEY = 'bgs.filePicker.history.v1'
const LAST_DIR_KEY = 'bgs.filePicker.lastDir.v1'

function storage(): Storage | null {
  try {
    return typeof window === 'undefined' ? null : window.localStorage
  } catch {
    return null
  }
}

function samePath(a: string, b: string): boolean {
  return a.toLowerCase() === b.toLowerCase()
}

function normalize(entries: unknown): PickerHistoryEntry[] {
  if (!Array.isArray(entries)) return []
  const result: PickerHistoryEntry[] = []
  for (const raw of entries) {
    if (!raw || typeof raw !== 'object') continue
    const value = raw as Partial<PickerHistoryEntry>
    if (typeof value.path !== 'string' || !value.path.trim()) continue
    if (value.kind !== 'file' && value.kind !== 'dir') continue
    result.push({
      path: value.path,
      kind: value.kind,
      usedAt: typeof value.usedAt === 'number' ? value.usedAt : 0,
    })
    if (result.length >= MAX_HISTORY_ENTRIES) break
  }
  return result
}

function persist(entries: PickerHistoryEntry[]): void {
  const store = storage()
  if (!store) return
  try {
    store.setItem(HISTORY_KEY, JSON.stringify(entries.slice(0, MAX_HISTORY_ENTRIES)))
  } catch {
    // History is best-effort; ignore quota or disabled storage.
  }
}

export function readPickerHistory(): PickerHistoryEntry[] {
  const store = storage()
  if (!store) return []
  try {
    return normalize(JSON.parse(store.getItem(HISTORY_KEY) ?? 'null'))
  } catch {
    return []
  }
}

export function pushPickerHistory(
  entries: PickerHistoryEntry[],
  entry: { path: string; kind: 'file' | 'dir' },
): PickerHistoryEntry[] {
  const path = entry.path.trim()
  if (!path) return entries
  const next = [
    { path, kind: entry.kind, usedAt: Date.now() },
    ...entries.filter((item) => !samePath(item.path, path)),
  ].slice(0, MAX_HISTORY_ENTRIES)
  persist(next)
  return next
}

export function removePickerHistory(
  entries: PickerHistoryEntry[],
  path: string,
): PickerHistoryEntry[] {
  const next = entries.filter((item) => !samePath(item.path, path))
  persist(next)
  return next
}

export function clearPickerHistory(): void {
  persist([])
}

export function readLastDirectory(): string {
  const store = storage()
  if (!store) return ''
  try {
    return store.getItem(LAST_DIR_KEY) ?? ''
  } catch {
    return ''
  }
}

export function writeLastDirectory(path: string): void {
  const store = storage()
  if (!store) return
  try {
    if (path) store.setItem(LAST_DIR_KEY, path)
    else store.removeItem(LAST_DIR_KEY)
  } catch {
    // Best-effort; ignore disabled storage.
  }
}

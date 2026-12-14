import { ref } from 'vue'

export type FormatLocale = 'zh-CN' | 'en-US'

const activeLocale = ref<FormatLocale>('zh-CN')
const formatterCache = new Map<string, Intl.DateTimeFormat>()

export function setFormatLocale(locale: string): void {
  activeLocale.value = locale.toLowerCase().startsWith('zh') ? 'zh-CN' : 'en-US'
}

export function getFormatLocale(): FormatLocale {
  return activeLocale.value
}

function formatter(kind: 'datetime' | 'time'): Intl.DateTimeFormat {
  const locale = activeLocale.value
  const key = `${locale}:${kind}`
  let existing = formatterCache.get(key)
  if (!existing) {
    existing = new Intl.DateTimeFormat(
      locale,
      kind === 'datetime'
        ? { dateStyle: 'medium', timeStyle: 'short' }
        : { timeStyle: 'medium' },
    )
    formatterCache.set(key, existing)
  }
  return existing
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return formatter('datetime').format(date)
}

export function formatTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return formatter('time').format(date)
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return '—'
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let value = bytes
  let unit = -1
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value.toFixed(value >= 100 ? 0 : 1)} ${units[unit]}`
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || ms <= 0) return '—'
  const totalSeconds = Math.round(ms / 1000)
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  const padded = String(seconds).padStart(2, '0')
  if (activeLocale.value === 'zh-CN') {
    return minutes === 0 ? `${seconds} 秒` : `${minutes} 分 ${padded} 秒`
  }
  return minutes === 0 ? `${seconds}s` : `${minutes}m ${padded}s`
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return `${Math.round(value)}%`
}

export function formatClock(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return '—'
  const totalSeconds = Math.max(0, Math.round(ms / 1000))
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return `${minutes}:${String(seconds).padStart(2, '0')}`
}

export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const seconds = Math.round((date.getTime() - Date.now()) / 1000)
  const formatter = new Intl.RelativeTimeFormat(activeLocale.value, { numeric: 'auto' })
  const steps: Array<[Intl.RelativeTimeFormatUnit, number]> = [
    ['second', 60],
    ['minute', 60],
    ['hour', 24],
    ['day', 30],
  ]
  let value = seconds
  for (const [unit, size] of steps) {
    if (Math.abs(value) < size) return formatter.format(Math.round(value), unit)
    value /= size
  }
  return formatter.format(Math.round(value), 'month')
}

export function titleCase(value: string): string {
  return value
    .toLowerCase()
    .split(/[_\s]+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}

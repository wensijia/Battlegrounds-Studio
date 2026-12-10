import { beforeEach, describe, expect, it } from 'vitest'
import {
  formatBytes,
  formatDuration,
  formatPercent,
  relativeTime,
  setFormatLocale,
  titleCase,
} from '../src/utils/format'

describe('format helpers', () => {
  beforeEach(() => {
    setFormatLocale('en-US')
  })

  it('formats byte sizes', () => {
    expect(formatBytes(0)).toBe('0 B')
    expect(formatBytes(1024)).toBe('1.0 KB')
    expect(formatBytes(5 * 1024 * 1024)).toBe('5.0 MB')
    expect(formatBytes(null)).toBe('—')
  })

  it('formats durations in English', () => {
    expect(formatDuration(0)).toBe('—')
    expect(formatDuration(12_000)).toBe('12s')
    expect(formatDuration(125_000)).toBe('2m 05s')
  })

  it('formats durations in Chinese', () => {
    setFormatLocale('zh-CN')
    expect(formatDuration(12_000)).toBe('12 秒')
    expect(formatDuration(125_000)).toBe('2 分 05 秒')
  })

  it('formats percentages', () => {
    expect(formatPercent(12.4)).toBe('12%')
    expect(formatPercent(Number.NaN)).toBe('—')
  })

  it('title-cases enum values', () => {
    expect(titleCase('GAME_ENDED')).toBe('Game Ended')
    expect(titleCase('process_fallback')).toBe('Process Fallback')
  })

  it('describes relative time', () => {
    const twoHoursAgo = new Date(Date.now() - 2 * 60 * 60 * 1000).toISOString()
    const rendered = relativeTime(twoHoursAgo)
    expect(rendered).toContain('2')
    expect(rendered).not.toBe('—')
    expect(relativeTime(null)).toBe('—')
  })
})

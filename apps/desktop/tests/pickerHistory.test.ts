import { beforeEach, describe, expect, it } from 'vitest'
import {
  MAX_HISTORY_ENTRIES,
  clearPickerHistory,
  pushPickerHistory,
  readLastDirectory,
  readPickerHistory,
  removePickerHistory,
  writeLastDirectory,
  type PickerHistoryEntry,
} from '../src/utils/pickerHistory'

describe('file picker history', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  it('keeps the newest entry first and dedupes case-insensitively', () => {
    let entries = pushPickerHistory([], { path: 'C:\\Music\\a.mp3', kind: 'file' })
    entries = pushPickerHistory(entries, { path: 'D:\\Songs', kind: 'dir' })
    entries = pushPickerHistory(entries, { path: 'c:\\music\\A.MP3', kind: 'file' })

    expect(entries.map((item) => item.path)).toEqual(['c:\\music\\A.MP3', 'D:\\Songs'])
    expect(entries[0]?.kind).toBe('file')
    expect(readPickerHistory().map((item) => item.path)).toEqual([
      'c:\\music\\A.MP3',
      'D:\\Songs',
    ])
  })

  it('caps the stored history length', () => {
    let entries: PickerHistoryEntry[] = []
    for (let index = 0; index < MAX_HISTORY_ENTRIES + 5; index += 1) {
      entries = pushPickerHistory(entries, {
        path: `C:\\Music\\track-${index}.mp3`,
        kind: 'file',
      })
    }
    expect(entries).toHaveLength(MAX_HISTORY_ENTRIES)
    expect(entries[0]?.path).toBe(`C:\\Music\\track-${MAX_HISTORY_ENTRIES + 4}.mp3`)
    expect(readPickerHistory()).toHaveLength(MAX_HISTORY_ENTRIES)
  })

  it('removes single entries and clears the history', () => {
    let entries = pushPickerHistory([], { path: 'C:\\Music', kind: 'dir' })
    entries = pushPickerHistory(entries, { path: 'C:\\Music\\a.mp3', kind: 'file' })

    entries = removePickerHistory(entries, 'c:\\music')
    expect(entries.map((item) => item.path)).toEqual(['C:\\Music\\a.mp3'])

    clearPickerHistory()
    expect(readPickerHistory()).toEqual([])
  })

  it('ignores malformed stored data', () => {
    window.localStorage.setItem('bgs.filePicker.history.v1', '{not json')
    expect(readPickerHistory()).toEqual([])

    window.localStorage.setItem(
      'bgs.filePicker.history.v1',
      JSON.stringify([{ path: 'C:\\Music', kind: 'dir' }, { path: '', kind: 'file' }, null]),
    )
    expect(readPickerHistory().map((item) => item.path)).toEqual(['C:\\Music'])
  })

  it('remembers the last directory', () => {
    writeLastDirectory('C:\\Music')
    expect(readLastDirectory()).toBe('C:\\Music')

    writeLastDirectory('')
    expect(readLastDirectory()).toBe('')
  })
})

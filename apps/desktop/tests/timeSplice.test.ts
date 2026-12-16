import { describe, expect, it } from 'vitest'
import type { TimeSpliceGapPolicy } from '../src/api/types'
import {
  computeTimeSpliceGaps,
  estimateTimeSplicedBodyMs,
  normalizeTimeSpliceRanges,
  normalizeTimeSpliceSpeed,
  syncTimeSpliceGapPolicies,
  timeSpliceGapKey,
  validateTimeSplice,
  type ResolvedTimeSpliceGap,
} from '../src/utils/timeSplice'

describe('time splice helpers', () => {
  it('sorts, merges and clones adjacent or overlapping ranges', () => {
    const input = [
      { start_ms: 40000, end_ms: 50000 },
      { start_ms: 10000, end_ms: 30000 },
      { start_ms: 25000, end_ms: 35000 },
    ]

    expect(normalizeTimeSpliceRanges(input)).toEqual([
      { start_ms: 10000, end_ms: 35000 },
      { start_ms: 40000, end_ms: 50000 },
    ])
    expect(input[0]).toEqual({ start_ms: 40000, end_ms: 50000 })
    expect(normalizeTimeSpliceRanges([
      { start_ms: 1000, end_ms: 3000 },
      { start_ms: 3000, end_ms: 5000 },
    ])).toEqual([{ start_ms: 1000, end_ms: 5000 }])
  })

  it('derives every unmarked gap in source order', () => {
    expect(computeTimeSpliceGaps(8000, [
      { start_ms: 1000, end_ms: 2000 },
      { start_ms: 4000, end_ms: 5000 },
    ])).toEqual([
      { start_ms: 0, end_ms: 1000 },
      { start_ms: 2000, end_ms: 4000 },
      { start_ms: 5000, end_ms: 8000 },
    ])
    expect(computeTimeSpliceGaps(5000, [{ start_ms: 1000, end_ms: 5000 }]))
      .toEqual([{ start_ms: 0, end_ms: 1000 }])
    expect(computeTimeSpliceGaps(5000, [{ start_ms: 0, end_ms: 5000 }])).toEqual([])
    expect(computeTimeSpliceGaps(0, [{ start_ms: 0, end_ms: 1000 }])).toEqual([])
  })

  it('estimates kept ranges and fallback fast-forwarded gaps without overlays', () => {
    const ranges = [
      { start_ms: 10000, end_ms: 30000 },
      { start_ms: 40000, end_ms: 50000 },
    ]

    expect(estimateTimeSplicedBodyMs(100000, ranges, undefined, 'FAST_FORWARD', 2)).toBe(65000)
    expect(estimateTimeSplicedBodyMs(100000, ranges, undefined, 'REMOVE', 2)).toBe(30000)
  })

  it('estimates each gap with its own action and speed', () => {
    const ranges = [
      { start_ms: 1000, end_ms: 2000 },
      { start_ms: 3002, end_ms: 4002 },
    ]
    const gaps: TimeSpliceGapPolicy[] = [
      { start_ms: 0, end_ms: 1000, mode: 'FAST_FORWARD', speed: 2 },
      { start_ms: 2000, end_ms: 3002, mode: 'REMOVE' },
      { start_ms: 4002, end_ms: 5002, mode: 'FAST_FORWARD', speed: 4 },
    ]

    // Kept: 1000 + 1000; gaps: 1000 / 2 + removed + 1000 / 4.
    expect(estimateTimeSplicedBodyMs(5002, ranges, gaps)).toBe(2750)
  })

  it('rounds every accelerated gap separately', () => {
    const ranges = [
      { start_ms: 1000, end_ms: 2000 },
      { start_ms: 3002, end_ms: 4002 },
    ]

    // Gaps: 1000ms, 1002ms and 1000ms -> 500 + 501 + 500ms.
    expect(estimateTimeSplicedBodyMs(5002, ranges, undefined, 'FAST_FORWARD', 2)).toBe(3501)
  })

  it('normalizes speeds used by template defaults or newly uncovered gaps', () => {
    expect(normalizeTimeSpliceSpeed(0)).toBe(1.1)
    expect(normalizeTimeSpliceSpeed(9)).toBe(8)
    expect(normalizeTimeSpliceSpeed(2.345)).toBe(2.35)
    expect(normalizeTimeSpliceSpeed(Number.NaN)).toBe(2)
    expect(normalizeTimeSpliceSpeed(Number.NaN, 4)).toBe(4)
  })

  it('keeps policies when a gap is split and falls back when a gap is newly uncovered', () => {
    const previous: ResolvedTimeSpliceGap[] = [
      { start_ms: 0, end_ms: 1000, mode: 'REMOVE', speed: 2 },
      { start_ms: 2000, end_ms: 4000, mode: 'FAST_FORWARD', speed: 4 },
      { start_ms: 5000, end_ms: 8000, mode: 'FAST_FORWARD', speed: 6 },
    ]

    expect(syncTimeSpliceGapPolicies(8000, [
      { start_ms: 1000, end_ms: 2000 },
      { start_ms: 2500, end_ms: 3000 },
      { start_ms: 4000, end_ms: 5000 },
    ], previous)).toEqual([
      { start_ms: 0, end_ms: 1000, mode: 'REMOVE', speed: 2 },
      { start_ms: 2000, end_ms: 2500, mode: 'FAST_FORWARD', speed: 4 },
      { start_ms: 3000, end_ms: 4000, mode: 'FAST_FORWARD', speed: 4 },
      { start_ms: 5000, end_ms: 8000, mode: 'FAST_FORWARD', speed: 6 },
    ])
    expect(syncTimeSpliceGapPolicies(8000, [
      { start_ms: 1000, end_ms: 2000 },
    ], previous, 'REMOVE', 3)).toEqual([
      { start_ms: 0, end_ms: 1000, mode: 'REMOVE', speed: 2 },
      { start_ms: 2000, end_ms: 8000, mode: 'REMOVE', speed: 3 },
    ])
  })

  it('uses template defaults for gaps with no previous policy and merges uniform policies', () => {
    expect(syncTimeSpliceGapPolicies(8000, [
      { start_ms: 1000, end_ms: 2000 },
      { start_ms: 4000, end_ms: 5000 },
    ], [], 'FAST_FORWARD', 1.5)).toEqual([
      { start_ms: 0, end_ms: 1000, mode: 'FAST_FORWARD', speed: 1.5 },
      { start_ms: 2000, end_ms: 4000, mode: 'FAST_FORWARD', speed: 1.5 },
      { start_ms: 5000, end_ms: 8000, mode: 'FAST_FORWARD', speed: 1.5 },
    ])
    const uniform: ResolvedTimeSpliceGap[] = [
      { start_ms: 0, end_ms: 1000, mode: 'FAST_FORWARD', speed: 4 },
      { start_ms: 1000, end_ms: 2000, mode: 'FAST_FORWARD', speed: 4 },
    ]
    expect(syncTimeSpliceGapPolicies(2000, [], uniform, 'REMOVE', 3)).toEqual([
      { start_ms: 0, end_ms: 2000, mode: 'FAST_FORWARD', speed: 4 },
    ])
  })

  it('builds stable gap keys from each gap bounds', () => {
    expect(timeSpliceGapKey({ start_ms: 2000, end_ms: 4000 })).toBe('2000:4000')
  })

  it('reports empty, invalid, too many and fallback speed errors before submission', () => {
    const one = [{ start_ms: 1000, end_ms: 2000 }]

    expect(validateTimeSplice(0, one, 8)).toBe('NO_RECORDING_DURATION')
    expect(validateTimeSplice(5000, [], 8)).toBe('TIME_SPLICE_RANGES_EMPTY')
    expect(validateTimeSplice(5000, [{ start_ms: 2000, end_ms: 2000 }], 8))
      .toBe('TIME_SPLICE_RANGE_INVALID')
    expect(validateTimeSplice(5000, [{ start_ms: 0, end_ms: 5001 }], 8))
      .toBe('TIME_SPLICE_RANGE_INVALID')
    expect(validateTimeSplice(5000, [
      { start_ms: 0, end_ms: 1000 },
      { start_ms: 2000, end_ms: 3000 },
    ], 1)).toBe('TIME_SPLICE_TOO_MANY_RANGES')
    expect(validateTimeSplice(5000, one, 8, undefined, 'FAST_FORWARD', 1))
      .toBe('TIME_SPLICE_SPEED_INVALID')
    expect(validateTimeSplice(5000, one, 8, undefined, 'REMOVE', 1)).toBeNull()
    expect(validateTimeSplice(5000, one, 8)).toBeNull()
  })

  it('requires explicit gap policies to align and validates each fast-forward speed', () => {
    const one = [{ start_ms: 1000, end_ms: 2000 }]
    const gaps: TimeSpliceGapPolicy[] = [
      { start_ms: 0, end_ms: 1000, mode: 'FAST_FORWARD', speed: 4 },
      { start_ms: 2000, end_ms: 5000, mode: 'REMOVE' },
    ]

    expect(validateTimeSplice(5000, one, 8, gaps)).toBeNull()
    expect(validateTimeSplice(5000, one, 8, gaps.slice(0, 1))).toBe('TIME_SPLICE_GAP_INVALID')
    expect(validateTimeSplice(5000, one, 8, [
      { start_ms: 0, end_ms: 1000, mode: 'FAST_FORWARD', speed: 4 },
      { start_ms: 2000, end_ms: 4999, mode: 'REMOVE' },
    ])).toBe('TIME_SPLICE_GAP_INVALID')
    expect(validateTimeSplice(5000, one, 8, [
      { start_ms: 0, end_ms: 1000, mode: 'FAST_FORWARD', speed: 1 },
      { start_ms: 2000, end_ms: 5000, mode: 'REMOVE' },
    ])).toBe('TIME_SPLICE_SPEED_INVALID')
    expect(validateTimeSplice(5000, one, 8, [
      { start_ms: 0, end_ms: 1000, mode: 'REMOVE' },
      { start_ms: 2000, end_ms: 5000, mode: 'REMOVE' },
    ])).toBeNull()
  })

  it('counts merged ranges against the segment limit', () => {
    const overlapping = [
      { start_ms: 0, end_ms: 2000 },
      { start_ms: 1000, end_ms: 3000 },
    ]

    expect(validateTimeSplice(5000, overlapping, 1)).toBeNull()
  })
})

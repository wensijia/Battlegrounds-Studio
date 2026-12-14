import { describe, expect, it } from 'vitest'
import type { PlaybackSegment } from '../src/api/types'
import {
  buildPlaybackRows,
  estimateOutputMs,
  segmentOutputMs,
} from '../src/utils/timeline'

function segment(overrides: Partial<PlaybackSegment>): PlaybackSegment {
  return {
    index: 0,
    source_start_ms: 0,
    source_end_ms: 10_000,
    output_start_ms: 0,
    output_end_ms: 0,
    speed: 1,
    segment_type: 'RECRUIT_NORMAL',
    protected: false,
    protection_reason: null,
    speed_reason: 'default',
    event_refs: [],
    locked: false,
    ...overrides,
  }
}

describe('timeline helpers', () => {
  it('computes output duration from speed', () => {
    expect(segmentOutputMs(segment({ speed: 2 }))).toBe(5_000)
    expect(segmentOutputMs(segment({ speed: 5 }))).toBe(2_000)
  })

  it('lays segments out after the opening', () => {
    const rows = buildPlaybackRows(
      [
        segment({ index: 0, source_start_ms: 0, source_end_ms: 10_000, speed: 2 }),
        segment({ index: 1, source_start_ms: 10_000, source_end_ms: 20_000, speed: 4 }),
      ],
      4_500,
    )
    expect(rows[0]!.local_start_ms).toBe(4_500)
    expect(rows[0]!.local_end_ms).toBe(9_500)
    expect(rows[1]!.local_start_ms).toBe(9_500)
    expect(rows[1]!.local_end_ms).toBe(12_000)
  })

  it('includes opening and tail in the estimate', () => {
    const rows = buildPlaybackRows(
      [segment({ source_end_ms: 10_000, speed: 2 })],
      4_500,
    )
    expect(estimateOutputMs(rows, 4_500, 7_000)).toBe(16_500)
  })
})

import type { PlaybackSegment } from '../api/types'

export interface PlaybackRow extends PlaybackSegment {
  local_start_ms: number
  local_end_ms: number
  local_duration_ms: number
}

export function segmentOutputMs(segment: PlaybackSegment): number {
  const speed = Math.max(0.01, segment.speed)
  return Math.max(
    1,
    Math.round((segment.source_end_ms - segment.source_start_ms) / speed),
  )
}

export function buildPlaybackRows(
  segments: PlaybackSegment[],
  leadInMs = 0,
): PlaybackRow[] {
  let cursor = Math.max(0, leadInMs)
  return segments.map((segment) => {
    const duration = segmentOutputMs(segment)
    const row: PlaybackRow = {
      ...segment,
      local_start_ms: cursor,
      local_end_ms: cursor + duration,
      local_duration_ms: duration,
    }
    cursor += duration
    return row
  })
}

export function estimateOutputMs(
  rows: PlaybackRow[],
  leadInMs: number,
  tailMs: number,
): number {
  const body = rows.reduce((sum, row) => sum + row.local_duration_ms, 0)
  return Math.max(0, leadInMs) + body + Math.max(0, tailMs)
}

import type {
  TimeSpliceGapMode,
  TimeSpliceGapPolicy,
  TimeSpliceRange,
} from '../api/types'

export interface ResolvedTimeSpliceGap extends TimeSpliceRange {
  mode: TimeSpliceGapMode
  speed: number
}

export type TimeSpliceValidationError =
  | 'NO_RECORDING_DURATION'
  | 'TIME_SPLICE_RANGES_EMPTY'
  | 'TIME_SPLICE_RANGE_INVALID'
  | 'TIME_SPLICE_TOO_MANY_RANGES'
  | 'TIME_SPLICE_GAP_INVALID'
  | 'TIME_SPLICE_SPEED_INVALID'

/**
 * Sort source ranges and merge adjacent or overlapping ones. The backend
 * applies the same normalization, so the preview and stored plan agree.
 */
export function normalizeTimeSpliceRanges(
  ranges: readonly TimeSpliceRange[],
): TimeSpliceRange[] {
  const ordered = ranges
    .map((range) => ({
      start_ms: Math.round(range.start_ms),
      end_ms: Math.round(range.end_ms),
    }))
    .sort((a, b) => a.start_ms - b.start_ms || a.end_ms - b.end_ms)
  const merged: TimeSpliceRange[] = []
  for (const range of ordered) {
    const previous = merged[merged.length - 1]
    if (previous && range.start_ms <= previous.end_ms) {
      previous.end_ms = Math.max(previous.end_ms, range.end_ms)
    } else {
      merged.push({ ...range })
    }
  }
  return merged
}

export function timeSpliceGapKey(gap: Pick<TimeSpliceRange, 'start_ms' | 'end_ms'>): string {
  return `${gap.start_ms}:${gap.end_ms}`
}

export function normalizeTimeSpliceSpeed(value: number, fallback = 2): number {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return normalizeTimeSpliceSpeed(fallback, 2)
  return Math.min(8, Math.max(1.1, Math.round(numeric * 100) / 100))
}

/**
 * Derive every unmarked gap in source order. Kept ranges are normalized first,
 * so adjacent or overlapping markings never create a zero-length gap.
 */
export function computeTimeSpliceGaps(
  durationMs: number,
  ranges: readonly TimeSpliceRange[],
): TimeSpliceRange[] {
  if (!Number.isFinite(durationMs) || durationMs <= 0) return []
  const bounds: TimeSpliceRange[] = []
  let cursor = 0
  for (const range of normalizeTimeSpliceRanges(ranges)) {
    const start = Math.max(0, Math.min(durationMs, range.start_ms))
    const end = Math.max(0, Math.min(durationMs, range.end_ms))
    if (end <= cursor) continue
    if (start > cursor) bounds.push({ start_ms: cursor, end_ms: start })
    cursor = end
    if (cursor >= durationMs) break
  }
  if (cursor < durationMs) bounds.push({ start_ms: cursor, end_ms: durationMs })
  return bounds
}

/**
 * Keep a gap's policy while adding or removing other kept ranges when possible:
 * a split gap inherits the original policy, and a merged gap keeps it only when
 * every covered gap had the same action/speed. Newly uncovered gaps use the
 * template defaults.
 */
export function syncTimeSpliceGapPolicies(
  durationMs: number,
  ranges: readonly TimeSpliceRange[],
  previous: readonly ResolvedTimeSpliceGap[],
  fallbackMode: TimeSpliceGapMode = 'FAST_FORWARD',
  fallbackSpeed = 2,
): ResolvedTimeSpliceGap[] {
  const fallback = {
    mode: fallbackMode,
    speed: normalizeTimeSpliceSpeed(fallbackSpeed),
  }
  return computeTimeSpliceGaps(durationMs, ranges).map((gap) => {
    const overlapping = previous.filter(
      (policy) => policy.start_ms < gap.end_ms && policy.end_ms > gap.start_ms,
    )
    const coveredMs = overlapping.reduce(
      (total, policy) =>
        total
        + Math.max(
          0,
          Math.min(policy.end_ms, gap.end_ms) - Math.max(policy.start_ms, gap.start_ms),
        ),
      0,
    )
    const first = overlapping[0]
    const inherited =
      first
      && coveredMs === gap.end_ms - gap.start_ms
      && overlapping.every(
        (policy) =>
          policy.mode === first.mode
          && (
            first.mode === 'REMOVE'
            || normalizeTimeSpliceSpeed(policy.speed)
              === normalizeTimeSpliceSpeed(first.speed)
          ),
      )
        ? first
        : null
    return {
      ...gap,
      mode: inherited ? inherited.mode : fallback.mode,
      speed: normalizeTimeSpliceSpeed(inherited ? inherited.speed : fallback.speed),
    }
  })
}

/**
 * Estimate the game-picture duration after splicing. Opening, interaction and
 * outro overlays are intentionally excluded; the server adds those when it
 * builds the playback plan.
 */
export function estimateTimeSplicedBodyMs(
  durationMs: number,
  ranges: readonly TimeSpliceRange[],
  gapPolicies?: readonly TimeSpliceGapPolicy[],
  fallbackMode: TimeSpliceGapMode = 'FAST_FORWARD',
  fallbackSpeed = 2,
): number {
  if (durationMs <= 0) return 0
  let cursor = 0
  let total = 0
  for (const range of normalizeTimeSpliceRanges(ranges)) {
    const start = Math.max(0, Math.min(durationMs, range.start_ms))
    const end = Math.max(0, Math.min(durationMs, range.end_ms))
    if (end > start) total += Math.max(1, end - start)
    cursor = Math.max(cursor, end)
  }
  for (const gap of computeTimeSpliceGaps(durationMs, ranges)) {
    const policy = gapPolicies?.find(
      (item) => item.start_ms === gap.start_ms && item.end_ms === gap.end_ms,
    )
    const mode = policy?.mode ?? fallbackMode
    if (mode === 'REMOVE') continue
    const speed = policy?.speed ?? fallbackSpeed
    const length = gap.end_ms - gap.start_ms
    total += Math.max(1, Math.round(length / Math.max(speed, 0.01)))
  }
  return total
}

export function validateTimeSplice(
  durationMs: number,
  ranges: readonly TimeSpliceRange[],
  maxSegments: number,
  gapPolicies?: readonly TimeSpliceGapPolicy[],
  fallbackMode: TimeSpliceGapMode = 'FAST_FORWARD',
  fallbackSpeed = 2,
): TimeSpliceValidationError | null {
  if (!Number.isFinite(durationMs) || durationMs <= 0) {
    return 'NO_RECORDING_DURATION'
  }
  if (ranges.length === 0) return 'TIME_SPLICE_RANGES_EMPTY'
  for (const range of ranges) {
    if (
      !Number.isFinite(range.start_ms)
      || !Number.isFinite(range.end_ms)
      || range.start_ms < 0
      || range.end_ms <= range.start_ms
      || range.end_ms > durationMs
    ) {
      return 'TIME_SPLICE_RANGE_INVALID'
    }
  }
  if (normalizeTimeSpliceRanges(ranges).length > maxSegments) {
    return 'TIME_SPLICE_TOO_MANY_RANGES'
  }
  const derivedGaps = computeTimeSpliceGaps(durationMs, ranges)
  if (
    gapPolicies !== undefined
    && (
      gapPolicies.length !== derivedGaps.length
      || gapPolicies.some(
        (policy, index) =>
          policy.start_ms !== derivedGaps[index]?.start_ms
          || policy.end_ms !== derivedGaps[index]?.end_ms,
      )
    )
  ) {
    return 'TIME_SPLICE_GAP_INVALID'
  }
  for (let index = 0; index < derivedGaps.length; index += 1) {
    const policy = gapPolicies?.[index]
    const mode = policy?.mode ?? fallbackMode
    if (mode !== 'FAST_FORWARD' && mode !== 'REMOVE') return 'TIME_SPLICE_GAP_INVALID'
    if (mode !== 'FAST_FORWARD') continue
    const speed = policy?.speed ?? fallbackSpeed
    if (!Number.isFinite(speed) || speed < 1.1 || speed > 8) {
      return 'TIME_SPLICE_SPEED_INVALID'
    }
  }
  return null
}

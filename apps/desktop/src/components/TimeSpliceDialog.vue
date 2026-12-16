<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type {
  TimeSpliceGapMode,
  TimeSpliceRange,
  TimeSpliceSelection,
} from '../api/types'
import { formatClock, formatDuration } from '../utils/format'
import {
  estimateTimeSplicedBodyMs,
  normalizeTimeSpliceRanges,
  normalizeTimeSpliceSpeed,
  syncTimeSpliceGapPolicies,
  timeSpliceGapKey,
  validateTimeSplice,
  type ResolvedTimeSpliceGap,
  type TimeSpliceValidationError,
} from '../utils/timeSplice'

const props = withDefaults(
  defineProps<{
    open: boolean
    videoSrc?: string
    durationMs?: number
    maxSegments?: number
    defaultGapMode?: TimeSpliceGapMode
    defaultGapSpeed?: number
    busy?: boolean
    error?: string | null
  }>(),
  {
    videoSrc: '',
    durationMs: 0,
    maxSegments: 8,
    defaultGapMode: 'FAST_FORWARD',
    defaultGapSpeed: 2,
    busy: false,
    error: null,
  },
)

const emit = defineEmits<{
  confirm: [selection: TimeSpliceSelection]
  cancel: []
}>()

const { t } = useI18n()
const dialog = ref<HTMLElement | null>(null)
const closeButton = ref<HTMLButtonElement | null>(null)
const videoEl = ref<HTMLVideoElement | null>(null)
const ranges = ref<TimeSpliceRange[]>([])
const markStartMs = ref<number | null>(null)
const currentMs = ref(0)
const observedDurationMs = ref(0)
const gapPolicies = ref<ResolvedTimeSpliceGap[]>([])
const selectedGapKeys = ref<string[]>([])
const bulkMode = ref<TimeSpliceGapMode>('FAST_FORWARD')
const bulkSpeed = ref(2)
const localError = ref<TimeSpliceValidationError | null>(null)
const dragging = ref(false)
let previousFocus: HTMLElement | null = null
let previousOverflow = ''

const effectiveDurationMs = computed(() =>
  props.durationMs > 0 ? props.durationMs : observedDurationMs.value,
)
const durationForScale = computed(() => Math.max(1, effectiveDurationMs.value))
const canUseVideo = computed(() => Boolean(props.videoSrc) && effectiveDurationMs.value > 0)
const validationError = computed(() =>
  validateTimeSplice(
    effectiveDurationMs.value,
    ranges.value,
    props.maxSegments,
    gapPolicies.value,
    props.defaultGapMode,
    normalizeTimeSpliceSpeed(props.defaultGapSpeed),
  ),
)
const estimatedMs = computed<number | null>(() => {
  if (validationError.value !== null) return null
  return estimateTimeSplicedBodyMs(
    effectiveDurationMs.value,
    ranges.value,
    gapPolicies.value,
    props.defaultGapMode,
    normalizeTimeSpliceSpeed(props.defaultGapSpeed),
  )
})
const selectedMs = computed(() =>
  ranges.value.reduce((total, range) => total + Math.max(0, range.end_ms - range.start_ms), 0),
)
const allGapsSelected = computed(
  () =>
    gapPolicies.value.length > 0
    && gapPolicies.value.every((gap) => selectedGapKeys.value.includes(timeSpliceGapKey(gap))),
)
const someGapsSelected = computed(() =>
  gapPolicies.value.some((gap) => selectedGapKeys.value.includes(timeSpliceGapKey(gap))),
)
const selectedGapCount = computed(
  () =>
    gapPolicies.value.filter((gap) => selectedGapKeys.value.includes(timeSpliceGapKey(gap)))
      .length,
)
const markStartPercent = computed(() =>
  markStartMs.value === null ? 0 : percentOf(markStartMs.value),
)
const playheadPercent = computed(() => percentOf(currentMs.value))

const localErrorMessage = computed<string | null>(() => {
  switch (localError.value) {
    case 'NO_RECORDING_DURATION':
      return t('timeSplice.errorDuration')
    case 'TIME_SPLICE_RANGES_EMPTY':
      return t('timeSplice.errorEmpty')
    case 'TIME_SPLICE_RANGE_INVALID':
      return t('timeSplice.errorRange')
    case 'TIME_SPLICE_TOO_MANY_RANGES':
      return t('timeSplice.errorTooMany', { max: props.maxSegments })
    case 'TIME_SPLICE_GAP_INVALID':
      return t('timeSplice.errorGap')
    case 'TIME_SPLICE_SPEED_INVALID':
      return t('timeSplice.errorSpeed')
    default:
      return null
  }
})
const visibleError = computed(() => localErrorMessage.value ?? props.error ?? null)

function percentOf(ms: number): number {
  if (effectiveDurationMs.value <= 0) return 0
  return Math.min(100, Math.max(0, (ms / effectiveDurationMs.value) * 100))
}

function rangeStyle(range: TimeSpliceRange): Record<string, string> {
  const left = percentOf(range.start_ms)
  const right = percentOf(range.end_ms)
  return { left: `${left}%`, width: `${Math.max(0, right - left)}%` }
}

function reset(): void {
  ranges.value = []
  markStartMs.value = null
  currentMs.value = 0
  observedDurationMs.value = 0
  gapPolicies.value = []
  selectedGapKeys.value = []
  bulkMode.value = props.defaultGapMode
  bulkSpeed.value = normalizeTimeSpliceSpeed(props.defaultGapSpeed)
  localError.value = null
}

function syncGapPolicies(): void {
  if (ranges.value.length === 0) {
    gapPolicies.value = []
    selectedGapKeys.value = []
    return
  }
  const next = syncTimeSpliceGapPolicies(
    effectiveDurationMs.value,
    ranges.value,
    gapPolicies.value,
    props.defaultGapMode,
    normalizeTimeSpliceSpeed(props.defaultGapSpeed),
  )
  gapPolicies.value = next
  const currentKeys = new Set(next.map(timeSpliceGapKey))
  selectedGapKeys.value = selectedGapKeys.value.filter((key) => currentKeys.has(key))
}

function releaseDialog(restoreFocus: boolean): void {
  videoEl.value?.pause()
  document.removeEventListener('keydown', onKeydown)
  document.body.style.overflow = previousOverflow
  if (restoreFocus && previousFocus) previousFocus.focus()
  previousFocus = null
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      reset()
      previousFocus = document.activeElement as HTMLElement | null
      previousOverflow = document.body.style.overflow
      document.addEventListener('keydown', onKeydown)
      document.body.style.overflow = 'hidden'
      await nextTick()
      closeButton.value?.focus()
      if (videoEl.value) {
        try {
          videoEl.value.currentTime = 0
        } catch {
          // Metadata is not available yet; loadedmetadata will leave it at zero.
        }
      }
    } else {
      releaseDialog(true)
    }
  },
  { immediate: true },
)

watch(effectiveDurationMs, () => {
  syncGapPolicies()
})

onBeforeUnmount(() => {
  releaseDialog(false)
})

function close(): void {
  if (props.busy) return
  emit('cancel')
}

function onBackdrop(event: MouseEvent): void {
  if (event.target === event.currentTarget) close()
}

function onKeydown(event: KeyboardEvent): void {
  if (!props.open) return
  if (event.key === 'Escape') {
    event.preventDefault()
    close()
    return
  }
  if (event.key !== 'Tab' || !dialog.value) return
  const focusable = dialog.value.querySelectorAll<HTMLElement>(
    'button:not(:disabled), input:not(:disabled), select:not(:disabled), video[controls], [tabindex]:not([tabindex="-1"])',
  )
  if (focusable.length === 0) return
  const first = focusable[0]
  const last = focusable[focusable.length - 1]
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last?.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first?.focus()
  }
}

function seekTo(ms: number): void {
  const bounded = Math.round(Math.min(effectiveDurationMs.value, Math.max(0, ms)))
  currentMs.value = bounded
  if (!videoEl.value || !props.videoSrc) return
  try {
    videoEl.value.currentTime = bounded / 1000
  } catch {
    // A seek before metadata is ready is harmless; the user can retry.
  }
}

function onLoadedMetadata(): void {
  const video = videoEl.value
  if (!video) return
  if (Number.isFinite(video.duration) && video.duration > 0) {
    observedDurationMs.value = Math.round(video.duration * 1000)
  }
}

function onTimeUpdate(): void {
  const video = videoEl.value
  if (!video) return
  currentMs.value = Math.round(video.currentTime * 1000)
}

function onSliderInput(event: Event): void {
  seekTo(Number((event.target as HTMLInputElement).value))
}

function seekFromPointer(event: PointerEvent): void {
  if (effectiveDurationMs.value <= 0) return
  const track = event.currentTarget as HTMLElement
  const rect = track.getBoundingClientRect()
  if (rect.width <= 0) return
  const ratio = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width))
  seekTo(Math.round(ratio * effectiveDurationMs.value))
}

function onTrackPointerDown(event: PointerEvent): void {
  if (effectiveDurationMs.value <= 0) return
  dragging.value = true
  ;(event.currentTarget as HTMLElement).setPointerCapture?.(event.pointerId)
  videoEl.value?.pause()
  seekFromPointer(event)
}

function onTrackPointerMove(event: PointerEvent): void {
  if (dragging.value) seekFromPointer(event)
}

function onTrackPointerUp(event: PointerEvent): void {
  dragging.value = false
  ;(event.currentTarget as HTMLElement).releasePointerCapture?.(event.pointerId)
}

function clearError(): void {
  localError.value = null
}

function toggleAllGaps(event: Event): void {
  const checked = (event.target as HTMLInputElement).checked
  selectedGapKeys.value = checked ? gapPolicies.value.map(timeSpliceGapKey) : []
}

function applyBulkGapPolicy(): void {
  if (selectedGapKeys.value.length === 0 || props.busy) return
  const mode = bulkMode.value
  const speed = Number(bulkSpeed.value)
  if (mode === 'FAST_FORWARD' && (!Number.isFinite(speed) || speed < 1.1 || speed > 8)) {
    localError.value = 'TIME_SPLICE_SPEED_INVALID'
    return
  }
  const selected = new Set(selectedGapKeys.value)
  for (const gap of gapPolicies.value) {
    if (!selected.has(timeSpliceGapKey(gap))) continue
    gap.mode = mode
    if (mode === 'FAST_FORWARD') gap.speed = Math.round(speed * 100) / 100
  }
  localError.value = null
}

function markStart(): void {
  if (effectiveDurationMs.value <= 0) {
    localError.value = 'NO_RECORDING_DURATION'
    return
  }
  videoEl.value?.pause()
  markStartMs.value = Math.round(currentMs.value)
  localError.value = null
}

function markEnd(): void {
  if (markStartMs.value === null) return
  const end = Math.round(currentMs.value)
  if (end <= markStartMs.value) {
    localError.value = 'TIME_SPLICE_RANGE_INVALID'
    return
  }
  videoEl.value?.pause()
  const next = normalizeTimeSpliceRanges([
    ...ranges.value,
    { start_ms: markStartMs.value, end_ms: end },
  ])
  if (next.length > props.maxSegments) {
    localError.value = 'TIME_SPLICE_TOO_MANY_RANGES'
    return
  }
  ranges.value = next
  syncGapPolicies()
  markStartMs.value = null
  localError.value = null
}

function removeRange(index: number): void {
  ranges.value = ranges.value.filter((_, itemIndex) => itemIndex !== index)
  syncGapPolicies()
  localError.value = null
}

function locateStart(range: TimeSpliceRange): void {
  videoEl.value?.pause()
  seekTo(range.start_ms)
}

function confirm(): void {
  if (props.busy) return
  if (validationError.value !== null) {
    localError.value = validationError.value
    return
  }
  localError.value = null
  const selection: TimeSpliceSelection = {
    ranges: normalizeTimeSpliceRanges(ranges.value),
    gaps: gapPolicies.value.map((gap) => ({
      start_ms: gap.start_ms,
      end_ms: gap.end_ms,
      mode: gap.mode,
      ...(gap.mode === 'FAST_FORWARD'
        ? { speed: Math.round(Number(gap.speed) * 100) / 100 }
        : {}),
    })),
  }
  emit('confirm', selection)
}
</script>

<template>
  <Teleport to="body">
    <Transition name="dialog">
      <div v-if="open" class="dialog-backdrop" @click="onBackdrop">
        <div
          ref="dialog"
          class="dialog card splice-dialog"
          role="dialog"
          aria-modal="true"
          :aria-label="t('timeSplice.title')"
          data-testid="time-splice-dialog"
        >
          <header class="splice-head">
            <div>
              <div class="eyebrow">{{ t('timeSplice.eyebrow') }}</div>
              <h2 class="dialog-title">{{ t('timeSplice.title') }}</h2>
              <p class="dialog-message">{{ t('timeSplice.description') }}</p>
            </div>
            <button
              ref="closeButton"
              class="btn btn-ghost btn-sm"
              type="button"
              :disabled="busy"
              :aria-label="t('timeSplice.close')"
              @click="close"
            >
              ✕
            </button>
          </header>

          <div class="splice-grid">
            <section class="splice-preview" :aria-label="t('timeSplice.preview')">
              <div class="splice-video-frame">
                <video
                  v-if="videoSrc"
                  ref="videoEl"
                  :src="videoSrc"
                  controls
                  preload="metadata"
                  @loadedmetadata="onLoadedMetadata"
                  @timeupdate="onTimeUpdate"
                />
                <div v-else class="splice-no-video">{{ t('timeSplice.noVideo') }}</div>
              </div>

              <div class="splice-clock-row">
                <span class="mono">{{ formatClock(currentMs) }} / {{ formatClock(effectiveDurationMs) }}</span>
                <span class="muted small">{{ t('timeSplice.seekHint') }}</span>
              </div>
              <input
                class="splice-slider"
                type="range"
                min="0"
                :max="durationForScale"
                step="50"
                :value="currentMs"
                :disabled="!canUseVideo"
                :aria-label="t('timeSplice.currentPosition')"
                @input="onSliderInput"
              />

              <div
                class="splice-track"
                aria-hidden="true"
                @pointerdown="onTrackPointerDown"
                @pointermove="onTrackPointerMove"
                @pointerup="onTrackPointerUp"
                @pointercancel="onTrackPointerUp"
              >
                <div
                  v-for="(range, index) in ranges"
                  :key="`${range.start_ms}-${range.end_ms}-${index}`"
                  class="splice-track-range"
                  :style="rangeStyle(range)"
                  :title="`${formatClock(range.start_ms)} – ${formatClock(range.end_ms)}`"
                />
                <div
                  v-if="markStartMs !== null"
                  class="splice-track-mark"
                  :style="{ left: `${markStartPercent}%` }"
                />
                <div
                  class="splice-track-playhead"
                  :style="{ left: `${playheadPercent}%` }"
                />
              </div>
              <div class="splice-track-labels muted mono">
                <span>0:00</span>
                <span>{{ formatClock(effectiveDurationMs) }}</span>
              </div>

              <div class="splice-mark-actions">
                <button
                  class="btn"
                  type="button"
                  :disabled="!canUseVideo || busy"
                  data-testid="splice-mark-start"
                  @click="markStart"
                >
                  {{ t('timeSplice.markStart') }}
                </button>
                <button
                  class="btn btn-primary"
                  type="button"
                  :disabled="markStartMs === null || !canUseVideo || busy"
                  data-testid="splice-mark-end"
                  @click="markEnd"
                >
                  {{ t('timeSplice.markEnd') }}
                </button>
              </div>
              <p v-if="markStartMs !== null" class="splice-mark-hint">
                {{ t('timeSplice.startMarked', { time: formatClock(markStartMs) }) }}
              </p>
              <p v-else class="muted small splice-mark-hint">{{ t('timeSplice.markHint') }}</p>
            </section>

            <section class="splice-side">
              <div class="row spread splice-section-head">
                <strong>{{ t('timeSplice.rangesTitle', { count: ranges.length, max: maxSegments }) }}</strong>
                <span v-if="ranges.length > 0" class="muted small">
                  {{ t('timeSplice.selectedDuration', { duration: formatDuration(selectedMs) }) }}
                </span>
              </div>
              <ul v-if="ranges.length > 0" class="splice-range-list">
                <li v-for="(range, index) in ranges" :key="`${range.start_ms}-${range.end_ms}`" class="splice-range-row">
                  <span class="splice-range-index">{{ index + 1 }}</span>
                  <span class="mono">{{ formatClock(range.start_ms) }} → {{ formatClock(range.end_ms) }}</span>
                  <span class="muted small">{{ formatDuration(range.end_ms - range.start_ms) }}</span>
                  <span class="splice-range-spacer" />
                  <button
                    class="btn btn-ghost btn-sm"
                    type="button"
                    :disabled="busy"
                    :title="t('timeSplice.locateStart')"
                    @click="locateStart(range)"
                  >
                    {{ t('timeSplice.locateStart') }}
                  </button>
                  <button
                    class="btn btn-ghost btn-sm btn-danger-ghost"
                    type="button"
                    :disabled="busy"
                    data-testid="splice-remove-range"
                    @click="removeRange(index)"
                  >
                    {{ t('timeSplice.removeRange') }}
                  </button>
                </li>
              </ul>
              <p v-else class="splice-empty">{{ t('timeSplice.emptyRanges') }}</p>

              <div v-if="ranges.length > 0" class="splice-policy">
                <strong>{{ t('timeSplice.gapsTitle', { count: gapPolicies.length }) }}</strong>
                <p class="muted small splice-policy-hint">{{ t('timeSplice.gapHint') }}</p>

                <template v-if="gapPolicies.length > 0">
                  <div class="splice-gap-bulk">
                    <div class="row spread">
                      <label class="splice-check">
                        <input
                          type="checkbox"
                          :checked="allGapsSelected"
                          :indeterminate="someGapsSelected && !allGapsSelected"
                          :disabled="busy"
                          @change="toggleAllGaps"
                        />
                        <span>{{ t('timeSplice.selectAllGaps') }}</span>
                      </label>
                      <span class="muted small">
                        {{ t('timeSplice.selectedGaps', { count: selectedGapCount }) }}
                      </span>
                    </div>
                    <div class="splice-bulk-row">
                      <select
                        v-model="bulkMode"
                        class="select"
                        :disabled="busy"
                        :aria-label="t('timeSplice.bulkModeLabel')"
                        @change="clearError"
                      >
                        <option value="FAST_FORWARD">{{ t('timeSplice.gapFastForward') }}</option>
                        <option value="REMOVE">{{ t('timeSplice.gapRemove') }}</option>
                      </select>
                      <span v-if="bulkMode === 'FAST_FORWARD'" class="splice-speed-input">
                        <input
                          v-model.number="bulkSpeed"
                          class="input"
                          type="number"
                          min="1.1"
                          max="8"
                          step="0.1"
                          :disabled="busy"
                          :aria-label="t('timeSplice.bulkSpeedLabel')"
                          @input="clearError"
                        />
                        <span class="muted small">x</span>
                      </span>
                      <button
                        class="btn btn-sm"
                        type="button"
                        :disabled="busy || selectedGapCount === 0"
                        data-testid="splice-apply-gaps"
                        @click="applyBulkGapPolicy"
                      >
                        {{ t('timeSplice.applyToSelected', { count: selectedGapCount }) }}
                      </button>
                    </div>
                  </div>

                  <ul class="splice-gap-list">
                    <li
                      v-for="(gap, index) in gapPolicies"
                      :key="timeSpliceGapKey(gap)"
                      class="splice-gap-row"
                      :class="{ 'is-selected': selectedGapKeys.includes(timeSpliceGapKey(gap)) }"
                    >
                      <div class="splice-gap-main">
                        <input
                          v-model="selectedGapKeys"
                          type="checkbox"
                          :value="timeSpliceGapKey(gap)"
                          :disabled="busy"
                          :aria-label="t('timeSplice.selectGap', { index: index + 1 })"
                        />
                        <span class="splice-gap-index">
                          {{ t('timeSplice.gapIndex', { index: index + 1 }) }}
                        </span>
                        <span class="mono small">
                          {{ formatClock(gap.start_ms) }} → {{ formatClock(gap.end_ms) }}
                        </span>
                        <span class="muted small">
                          {{ formatDuration(gap.end_ms - gap.start_ms) }}
                        </span>
                      </div>
                      <div class="splice-gap-settings">
                        <select
                          v-model="gap.mode"
                          class="select"
                          :disabled="busy"
                          :aria-label="t('timeSplice.gapModeFor', { index: index + 1 })"
                          @change="clearError"
                        >
                          <option value="FAST_FORWARD">{{ t('timeSplice.gapFastForward') }}</option>
                          <option value="REMOVE">{{ t('timeSplice.gapRemove') }}</option>
                        </select>
                        <span v-if="gap.mode === 'FAST_FORWARD'" class="splice-speed-input">
                          <input
                            v-model.number="gap.speed"
                            class="input"
                            type="number"
                            min="1.1"
                            max="8"
                            step="0.1"
                            :disabled="busy"
                            :aria-label="t('timeSplice.gapSpeedFor', { index: index + 1 })"
                            @input="clearError"
                          />
                          <span class="muted small">x</span>
                        </span>
                        <span v-else class="muted small splice-gap-remove-hint">
                          {{ t('timeSplice.gapRemovedHint') }}
                        </span>
                      </div>
                    </li>
                  </ul>
                </template>
                <p v-else class="muted small splice-policy-hint">{{ t('timeSplice.noGaps') }}</p>
              </div>

              <div class="splice-estimate">
                <div class="row spread">
                  <span class="muted">{{ t('timeSplice.originalDuration') }}</span>
                  <strong>{{ formatDuration(effectiveDurationMs) }}</strong>
                </div>
                <div class="row spread">
                  <span class="muted">{{ t('timeSplice.estimatedDuration') }}</span>
                  <strong class="splice-estimate-value" data-testid="splice-estimate">
                    {{ estimatedMs === null ? '—' : formatDuration(estimatedMs) }}
                  </strong>
                </div>
                <p class="muted small splice-policy-hint">{{ t('timeSplice.estimateHint') }}</p>
              </div>
            </section>
          </div>

          <div v-if="visibleError" class="notice notice-error splice-error" role="alert">
            {{ visibleError }}
          </div>

          <footer class="dialog-actions">
            <button class="btn" type="button" :disabled="busy" @click="close">
              {{ t('timeSplice.cancel') }}
            </button>
            <button
              class="btn btn-primary"
              type="button"
              :disabled="busy"
              data-testid="splice-confirm"
              @click="confirm"
            >
              {{ busy ? t('timeSplice.generating') : t('timeSplice.confirm') }}
            </button>
          </footer>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.splice-dialog {
  width: min(1080px, 100%);
  max-height: calc(100vh - 48px);
  overflow: auto;
}

.splice-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.splice-head .eyebrow {
  margin-bottom: 4px;
}

.splice-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(340px, 1fr);
  gap: 22px;
  margin-top: 18px;
}

@media (max-width: 920px) {
  .splice-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

.splice-preview {
  min-width: 0;
}

.splice-video-frame {
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: #05070a;
  aspect-ratio: 16 / 9;
}

.splice-video-frame video {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: #000;
}

.splice-no-video {
  display: grid;
  place-items: center;
  height: 100%;
  padding: 20px;
  color: var(--muted);
  text-align: center;
}

.splice-clock-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 12px;
}

.splice-slider {
  width: 100%;
  accent-color: var(--accent);
  cursor: pointer;
}

.splice-track {
  position: relative;
  height: 34px;
  margin-top: 4px;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: 6px;
  background:
    repeating-linear-gradient(90deg, transparent 0, transparent calc(10% - 1px), var(--border) 10%);
  cursor: crosshair;
  touch-action: none;
  user-select: none;
}

.splice-track-range {
  position: absolute;
  top: 4px;
  bottom: 4px;
  min-width: 2px;
  border-radius: 4px;
  background: linear-gradient(180deg, var(--accent-strong), var(--accent));
  opacity: 0.9;
  pointer-events: none;
}

.splice-track-mark {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 0;
  border-left: 2px dashed var(--green);
  pointer-events: none;
}

.splice-track-playhead {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 0;
  border-left: 2px solid #fff;
  box-shadow: 0 0 6px rgba(255, 255, 255, 0.55);
  pointer-events: none;
}

.splice-track-labels {
  display: flex;
  justify-content: space-between;
  margin-top: 4px;
  font-size: 11px;
}

.splice-mark-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 14px;
}

.splice-mark-hint {
  min-height: 20px;
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--green);
}

.splice-side {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}

.splice-section-head {
  gap: 8px;
}

.splice-range-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 172px;
  margin: 0;
  padding: 0;
  overflow: auto;
  list-style: none;
}

.splice-range-row {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 7px 8px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
}

.splice-range-row .mono {
  font-size: 11px;
}

.splice-range-index {
  display: inline-grid;
  place-items: center;
  flex: 0 0 20px;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-size: 11px;
  font-weight: 700;
}

.splice-range-spacer {
  flex: 1 1 auto;
}

.splice-empty {
  margin: 0;
  padding: 16px 12px;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-sm);
  color: var(--muted);
  font-size: 13px;
  text-align: center;
}

.splice-policy,
.splice-estimate {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
}

.splice-speed-input {
  display: flex;
  align-items: center;
  gap: 6px;
}

.splice-speed-input .input {
  width: 90px;
  padding: 6px 9px;
  text-align: right;
}

.splice-gap-bulk {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 9px;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg);
}

.splice-check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.splice-check input,
.splice-gap-main input[type='checkbox'] {
  width: 14px;
  height: 14px;
  margin: 0;
  accent-color: var(--accent);
  cursor: pointer;
}

.splice-bulk-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
}

.splice-bulk-row .select,
.splice-gap-settings .select {
  flex: 1 1 112px;
  min-width: 112px;
  width: auto;
  padding: 6px 9px;
  font-size: 12px;
}

.splice-bulk-row .input,
.splice-gap-settings .input {
  width: 72px;
  padding: 6px 8px;
  font-size: 12px;
}

.splice-bulk-row .btn {
  flex: 0 1 auto;
  white-space: nowrap;
}

.splice-gap-list {
  display: flex;
  flex-direction: column;
  gap: 7px;
  max-height: 240px;
  margin: 0;
  padding: 0;
  overflow: auto;
  list-style: none;
}

.splice-gap-row {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 8px 9px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
}

.splice-gap-row.is-selected {
  border-color: var(--accent);
  box-shadow: inset 3px 0 0 var(--accent);
}

.splice-gap-main {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.splice-gap-main .mono {
  font-size: 11px;
}

.splice-gap-index {
  color: var(--accent-strong);
  font-size: 11px;
  font-weight: 700;
}

.splice-gap-settings {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
}

.splice-gap-remove-hint {
  white-space: nowrap;
}

.splice-policy-hint {
  margin: 0;
  line-height: 1.5;
}

.splice-estimate .row {
  justify-content: space-between;
  font-size: 13px;
}

.splice-estimate-value {
  color: var(--accent-strong);
}

.splice-error {
  margin-top: 16px;
}
</style>

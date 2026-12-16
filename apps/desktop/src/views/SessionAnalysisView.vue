<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import PageHeader from '../components/PageHeader.vue'
import FilePickerDialog from '../components/FilePickerDialog.vue'
import SpeedTimeline from '../components/SpeedTimeline.vue'
import StatusPill from '../components/StatusPill.vue'
import TimeSpliceDialog from '../components/TimeSpliceDialog.vue'
import EmptyState from '../components/EmptyState.vue'
import { ApiError, videoApi, analysisApi, sessionApi, recordingApi } from '../api'
import type {
  Analysis,
  GameEvent,
  Highlight,
  PlaybackPlan,
  PlaybackWarning,
  SessionDetail,
  TimeSpliceSelection,
  VideoTemplateSummary,
} from '../api/types'
import { useLabels } from '../i18n/labels'
import { formatDateTime, formatDuration, formatTime } from '../utils/format'
import { buildPlaybackRows, estimateOutputMs } from '../utils/timeline'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const labels = useLabels()

const sessionId = computed(() => String(route.params.id ?? ''))
const detail = ref<SessionDetail | null>(null)
const analysis = ref<Analysis | null>(null)
const timeline = ref<GameEvent[]>([])
const loading = ref(true)
const running = ref(false)
const generating = ref<string | null>(null)
const shortOrientation = ref<'LANDSCAPE' | 'PORTRAIT'>('LANDSCAPE')
const savingId = ref<string | null>(null)
const error = ref<string | null>(null)
const notice = ref<string | null>(null)
const edits = reactive<Record<string, { start: string; end: string }>>({})

const DEFAULT_TEMPLATE = 'battlegrounds_full_replay'
const templates = ref<VideoTemplateSummary[]>([])
const planTemplateId = ref(DEFAULT_TEMPLATE)
const bgmPathA = ref('')
const bgmPathB = ref('')
const bgmPickerOpen = ref(false)
const bgmPickerTarget = ref<'a' | 'b'>('a')
const plan = ref<PlaybackPlan | null>(null)
const timeSpliceOpen = ref(false)
const timeSpliceError = ref<string | null>(null)

const selectedTemplate = computed(() =>
  templates.value.find((item) => item.id === planTemplateId.value),
)
const timeSpliceSelected = computed(
  () => selectedTemplate.value?.time_splice_enabled === true,
)
const timeSpliceMaxSegments = computed(() => selectedTemplate.value?.time_splice_max_segments ?? 8)
const timeSpliceDefaultGapMode = computed(
  () => selectedTemplate.value?.time_splice_default_gap_mode ?? 'FAST_FORWARD',
)
const timeSpliceDefaultGapSpeed = computed(
  () => selectedTemplate.value?.time_splice_default_gap_speed ?? 2,
)
const timeSpliceVideoSrc = computed(() => {
  const recording = detail.value?.recording
  if (
    !recording ||
    recording.status !== 'COMPLETED' ||
    !recording.file_exists ||
    recording.error_message
  ) {
    return ''
  }
  return recordingApi.fileUrl(recording.id)
})

const bgmPickerInitial = computed(() =>
  bgmPickerTarget.value === 'b' ? bgmPathB.value.trim() : bgmPathA.value.trim(),
)

function openBgmPicker(target: 'a' | 'b'): void {
  bgmPickerTarget.value = target
  bgmPickerOpen.value = true
}

function applyBgmPath(path: string): void {
  if (bgmPickerTarget.value === 'b') bgmPathB.value = path
  else bgmPathA.value = path
  bgmPickerOpen.value = false
}

function selectedBgmPaths(): string[] {
  return [bgmPathA.value.trim(), bgmPathB.value.trim()].filter(Boolean)
}
const planBusy = ref(false)
const planDirty = ref(false)
const planNotice = ref<string | null>(null)
const planError = ref<string | null>(null)
const selectedSegment = ref<number | null>(null)

const planRows = computed(() =>
  plan.value ? buildPlaybackRows(plan.value.segments, plan.value.lead_in_ms) : [],
)

const planModeLabel = computed(() => {
  if (!plan.value) return '—'
  if (plan.value.strategy === 'UNIFORM_SPEED') {
    return t('analysisView.planModeUniform')
  }
  if (
    plan.value.strategy === 'CONTENT_FIRST'
    || plan.value.strategy === 'TARGET_DURATION'
  ) {
    return t('analysisView.planModeSegmented')
  }
  return t('analysisView.planModeOriginal')
})

const estimatedMs = computed(() =>
  plan.value
    ? estimateOutputMs(planRows.value, plan.value.lead_in_ms, plan.value.tail_ms)
    : 0,
)

const score = computed(() => Math.round(analysis.value?.highlight_score ?? 0))
const segments = computed(() => analysis.value?.highlights ?? [])
const keyCount = computed(() => timeline.value.filter((event) => event.is_key).length)

function clock(value: number | null): string {
  const total = Math.max(0, Math.round((value ?? 0) / 1000))
  const minutes = Math.floor(total / 60)
  const seconds = total % 60
  return `${minutes}:${String(seconds).padStart(2, '0')}`
}

function payloadNumber(event: GameEvent, key: string): number | null {
  const value = event.payload?.[key]
  return typeof value === 'number' ? value : null
}

function signed(value: number | null): string {
  if (value === null) return '—'
  return value > 0 ? `+${value}` : String(value)
}

function rewardCandidates(event: GameEvent): Array<{ card_id?: string; name?: string }> {
  const raw = event.payload?.candidates
  if (!Array.isArray(raw)) return []
  return raw.filter((item): item is { card_id?: string; name?: string } => Boolean(item) && typeof item === 'object')
}

function editFor(id: string): { start: string; end: string } {
  const existing = edits[id]
  if (existing) return existing
  const created = { start: '0', end: '0' }
  edits[id] = created
  return created
}

function syncEdits(rows: Highlight[]): void {
  for (const row of rows) {
    edits[row.id] = {
      start: String(Math.round(row.start_ms / 100) / 10),
      end: String(Math.round(row.end_ms / 100) / 10),
    }
  }
}

function analysisTone(status: string): 'ok' | 'warn' | 'bad' | 'neutral' {
  if (status === 'COMPLETED') return 'ok'
  if (status === 'RUNNING') return 'warn'
  if (status === 'FAILED') return 'bad'
  return 'neutral'
}

async function fetchPlan(): Promise<PlaybackPlan | null> {
  try {
    return await videoApi.playbackPlan(sessionId.value, planTemplateId.value)
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null
    throw err
  }
}

async function loadTemplates(): Promise<void> {
  try {
    templates.value = await videoApi.templates()
    const hasDefault = templates.value.some((item) => item.id === planTemplateId.value)
    if (!hasDefault && templates.value[0]) {
      planTemplateId.value = templates.value[0].id
    }
  } catch {
    templates.value = []
  }
}

async function refreshPlan(): Promise<void> {
  if (timeSpliceSelected.value) {
    plan.value = null
    planDirty.value = false
    selectedSegment.value = null
    planError.value = null
    planNotice.value = null
    return
  }
  planBusy.value = true
  planError.value = null
  planNotice.value = null
  planDirty.value = false
  selectedSegment.value = null
  try {
    plan.value = await fetchPlan()
  } catch (err) {
    plan.value = null
    planError.value =
      err instanceof ApiError ? err.message : t('analysisView.planSaveFailed')
  } finally {
    planBusy.value = false
  }
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const [nextDetail, nextAnalysis, nextTimeline] = await Promise.all([
      sessionApi.get(sessionId.value),
      analysisApi.get(sessionId.value),
      analysisApi.timeline(sessionId.value),
    ])
    detail.value = nextDetail
    analysis.value = nextAnalysis
    timeline.value = nextTimeline
    await loadTemplates()
    plan.value = selectedTemplate.value?.time_splice_enabled ? null : await fetchPlan()
    planDirty.value = false
    selectedSegment.value = null
    syncEdits(nextAnalysis.highlights)
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('analysisView.loadFailed')
  } finally {
    loading.value = false
  }
}

async function generatePlan(): Promise<void> {
  if (timeSpliceSelected.value) return
  planBusy.value = true
  planError.value = null
  planNotice.value = null
  try {
    plan.value = await videoApi.generatePlaybackPlan(
      sessionId.value,
      planTemplateId.value,
    )
    planDirty.value = false
    selectedSegment.value = null
    planNotice.value = t('analysisView.planGenerated')
  } catch (err) {
    planError.value =
      err instanceof ApiError ? err.message : t('analysisView.planSaveFailed')
  } finally {
    planBusy.value = false
  }
}

async function savePlan(): Promise<boolean> {
  if (!plan.value || timeSpliceSelected.value) return false
  planBusy.value = true
  planError.value = null
  planNotice.value = null
  try {
    plan.value = await videoApi.savePlaybackPlan(
      sessionId.value,
      plan.value.template_id,
      plan.value.segments.map((segment) => ({
        source_start_ms: segment.source_start_ms,
        source_end_ms: segment.source_end_ms,
        speed: segment.speed,
        locked: segment.locked,
      })),
    )
    planDirty.value = false
    planNotice.value = t('analysisView.planSaved')
    return true
  } catch (err) {
    planError.value =
      err instanceof ApiError ? err.message : t('analysisView.planSaveFailed')
    return false
  } finally {
    planBusy.value = false
  }
}

function setSpeed(index: number, value: number): void {
  if (!plan.value) return
  const segment = plan.value.segments[index]
  if (!segment || segment.protected) return
  segment.speed = Math.min(8, Math.max(0.5, Number(value) || 0.5))
  planDirty.value = true
}

function toggleLock(index: number): void {
  if (!plan.value) return
  const segment = plan.value.segments[index]
  if (!segment || segment.protected) return
  segment.locked = !segment.locked
  planDirty.value = true
}

function warningText(warning: PlaybackWarning): string {
  const detail = warning.detail ?? {}
  switch (warning.code) {
    case 'TARGET_UNREACHABLE_PROTECTED':
      return t('analysisView.warnUnreachable', {
        estimated: formatDuration(Number(detail.estimated_ms ?? 0)),
        target: formatDuration(Number(detail.target_ms ?? 0)),
      })
    case 'TARGET_BELOW_MINIMUM':
      return t('analysisView.warnBelowMinimum', {
        target: formatDuration(Number(detail.target_ms ?? 0)),
      })
    case 'TARGET_ABOVE_NATURAL':
      return t('analysisView.warnAboveNatural', {
        estimated: formatDuration(Number(detail.natural_ms ?? 0)),
      })
    case 'TARGET_OVERSHOOT_MANUAL':
      return t('analysisView.warnManual', {
        estimated: formatDuration(Number(detail.estimated_ms ?? 0)),
        target: formatDuration(Number(detail.target_ms ?? 0)),
      })
    case 'SEGMENTS_MERGED':
      return t('analysisView.warnMerged', { count: Number(detail.segments ?? 0) })
    default:
      return warning.code
  }
}

async function generateFullFromPlan(): Promise<void> {
  if (timeSpliceSelected.value) {
    timeSpliceError.value = null
    timeSpliceOpen.value = true
    return
  }
  if (!plan.value) return
  generating.value = 'plan'
  error.value = null
  try {
    if (planDirty.value) {
      const saved = await savePlan()
      if (!saved) return
    }
    await videoApi.create({
      session_id: sessionId.value,
      task_type: 'FULL_MATCH',
      orientation: 'LANDSCAPE',
      template_id: plan.value.template_id,
      bgm_paths: selectedBgmPaths(),
    })
    await router.push('/videos')
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('detail.generateFailed')
  } finally {
    generating.value = null
  }
}

async function submitTimeSplice(selection: TimeSpliceSelection): Promise<void> {
  if (!timeSpliceSelected.value) return
  generating.value = 'time-splice'
  timeSpliceError.value = null
  error.value = null
  try {
    await videoApi.create({
      session_id: sessionId.value,
      task_type: 'FULL_MATCH',
      orientation: 'LANDSCAPE',
      template_id: planTemplateId.value,
      bgm_paths: selectedBgmPaths(),
      time_splice: selection,
    })
    timeSpliceOpen.value = false
    await router.push('/videos')
  } catch (err) {
    const message = err instanceof ApiError ? err.message : t('detail.generateFailed')
    error.value = message
    timeSpliceError.value = message
  } finally {
    generating.value = null
  }
}

function cancelTimeSplice(): void {
  if (generating.value !== null) return
  timeSpliceOpen.value = false
  timeSpliceError.value = null
}

async function runAnalysis(): Promise<void> {
  running.value = true
  error.value = null
  notice.value = null
  try {
    await analysisApi.run(sessionId.value, true)
    await load()
    notice.value = t('analysisView.rerunStarted')
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('analysisView.runFailed')
  } finally {
    running.value = false
  }
}

async function generateShort(segment: Highlight): Promise<void> {
  generating.value = segment.id
  error.value = null
  try {
    await videoApi.create({
      session_id: sessionId.value,
      task_type: 'SHORT',
      orientation: shortOrientation.value,
      highlight_id: segment.id,
    })
    await router.push('/videos')
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('detail.generateFailed')
  } finally {
    generating.value = null
  }
}

async function saveSegment(segment: Highlight, status?: string): Promise<void> {
  const edit = edits[segment.id]
  if (!edit) return
  const start = Number(edit.start)
  const end = Number(edit.end)
  if (!Number.isFinite(start) || !Number.isFinite(end)) {
    error.value = t('analysisView.saveFailed')
    return
  }
  savingId.value = segment.id
  error.value = null
  try {
    const updated = await analysisApi.updateHighlight(segment.id, {
      start_ms: Math.round(start * 1000),
      end_ms: Math.round(end * 1000),
      status: status ?? 'EDITED',
    })
    const index = analysis.value?.highlights.findIndex((row) => row.id === segment.id) ?? -1
    if (analysis.value && index >= 0) analysis.value.highlights[index] = updated
    syncEdits([updated])
    notice.value = t('analysisView.saved')
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('analysisView.saveFailed')
  } finally {
    savingId.value = null
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <PageHeader
    :eyebrow="t('analysisView.eyebrow')"
    :title="detail ? formatDateTime(detail.started_at) : t('analysisView.loading')"
    :subtitle="sessionId"
  >
    <template #actions>
      <button
        class="btn btn-ghost"
        type="button"
        @click="router.push(`/sessions/${sessionId}`)"
      >
        {{ t('analysisView.back') }}
      </button>
      <button class="btn" type="button" :disabled="loading || running" @click="runAnalysis">
        {{ running ? t('analysisView.rerunning') : t('analysisView.rerun') }}
      </button>
    </template>
  </PageHeader>

  <div v-if="error" class="notice notice-error">{{ error }}</div>
  <div v-if="notice" class="notice notice-success">{{ notice }}</div>

  <div v-if="loading" class="stack">
    <div class="skeleton" style="height: 120px" />
    <div class="skeleton" style="height: 360px" />
  </div>

  <template v-else-if="analysis">
    <section class="detail-grid">
      <div class="card">
        <div class="kv">
          <dt>{{ t('analysisView.status') }}</dt>
          <dd>
            <StatusPill
              :label="labels.analysisStatus(analysis.analysis_status)"
              :tone="analysisTone(analysis.analysis_status)"
            />
          </dd>
        </div>
      </div>
      <div class="card">
        <div class="kv">
          <dt>{{ t('analysisView.score') }}</dt>
          <dd>{{ score }} / 100</dd>
        </div>
      </div>
      <div class="card">
        <div class="kv">
          <dt>{{ t('analysisView.segments') }}</dt>
          <dd>{{ segments.length }}</dd>
        </div>
      </div>
      <div class="card">
        <div class="kv">
          <dt>{{ t('analysisView.events') }}</dt>
          <dd>{{ timeline.length }}</dd>
        </div>
      </div>
      <div class="card">
        <div class="kv">
          <dt>{{ t('analysisView.keyEvents') }}</dt>
          <dd>{{ keyCount }}</dd>
        </div>
      </div>
      <div class="card">
        <div class="kv">
          <dt>{{ t('analysisView.run') }}</dt>
          <dd class="mono" style="font-size: 12px">
            {{ analysis.run?.id ?? t('analysisView.noRun') }}
          </dd>
          <dd class="faint">
            {{ t('analysisView.trigger') }}: {{ labels.analysisTrigger(analysis.run?.trigger_kind) }}
          </dd>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>{{ t('analysisView.speedTitle') }}</h2>
        <span class="spacer" />
        <select
          v-if="templates.length > 1"
          v-model="planTemplateId"
          class="select"
          style="width: auto"
          :aria-label="t('analysisView.planTemplate')"
          @change="refreshPlan"
        >
          <option v-for="item in templates" :key="item.id" :value="item.id">
            {{ item.name }}
          </option>
        </select>
        <StatusPill
          v-if="timeSpliceSelected"
          :label="t('analysisView.planModeTimeSplice')"
          tone="neutral"
        />
        <StatusPill
          v-else-if="plan"
          :label="plan.reachable ? t('analysisView.planOk') : t('analysisView.planUnreachable')"
          :tone="plan.reachable ? 'ok' : 'warn'"
        />
        <button
          v-if="!timeSpliceSelected"
          class="btn btn-sm"
          type="button"
          :disabled="planBusy"
          @click="generatePlan"
        >
          {{ plan ? t('analysisView.planRecalculate') : t('analysisView.planGenerate') }}
        </button>
      </div>

      <p v-if="planError" class="notice notice-error">{{ planError }}</p>
      <p v-if="planNotice" class="notice">{{ planNotice }}</p>
      <p v-if="plan?.stale" class="notice notice-warn">
        {{ t('analysisView.planStale') }}
      </p>
      <p v-if="timeSpliceSelected" class="muted small">
        {{ t('analysisView.planTimeSpliceHint') }}
      </p>
      <p v-else-if="!plan" class="muted small">{{ t('analysisView.planEmpty') }}</p>

      <template v-else>
        <div class="row wrap plan-summary">
          <span>{{ t('analysisView.planMode') }} <strong>{{ planModeLabel }}</strong></span>
          <span>{{ t('analysisView.planSource') }} <strong>{{ formatDuration(plan.source_duration_ms) }}</strong></span>
          <span>{{ t('analysisView.planEstimate') }} <strong>{{ formatDuration(estimatedMs) }}</strong></span>
          <span>
            {{ t('analysisView.planTarget') }}
            <strong>{{ plan.target_duration_ms ? formatDuration(plan.target_duration_ms) : t('analysisView.planNoTarget') }}</strong>
          </span>
        </div>

        <ul v-if="plan.warnings.length" class="plan-warnings">
          <li v-for="(warning, index) in plan.warnings" :key="`${warning.code}-${index}`">
            {{ warningText(warning) }}
          </li>
        </ul>

        <SpeedTimeline
          :segments="plan.segments"
          :selected="selectedSegment"
          @select="selectedSegment = $event"
        />

        <div class="plan-table">
          <table class="table">
            <thead>
              <tr>
                <th>#</th>
                <th>{{ t('analysisView.planType') }}</th>
                <th>{{ t('analysisView.planSourceRange') }}</th>
                <th>{{ t('analysisView.planOutputRange') }}</th>
                <th class="num">{{ t('analysisView.planSpeed') }}</th>
                <th>{{ t('analysisView.planLock') }}</th>
                <th>{{ t('analysisView.planReason') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="row in planRows"
                :key="row.index"
                :class="{ selected: selectedSegment === row.index }"
                @click="selectedSegment = row.index"
              >
                <td class="muted">{{ row.index + 1 }}</td>
                <td>
                  <StatusPill
                    :label="labels.segmentType(row.segment_type)"
                    :tone="row.protected ? 'warn' : 'neutral'"
                    :dot="false"
                  />
                </td>
                <td class="mono small">{{ clock(row.source_start_ms) }}–{{ clock(row.source_end_ms) }}</td>
                <td class="mono small">{{ clock(row.local_start_ms) }}–{{ clock(row.local_end_ms) }}</td>
                <td class="num">
                  <input
                    class="input plan-speed"
                    type="number"
                    min="1"
                    max="8"
                    step="0.1"
                    :value="row.speed"
                    :disabled="row.protected || planBusy"
                    @change="setSpeed(row.index, Number(($event.target as HTMLInputElement).value))"
                  />
                </td>
                <td>
                  <label class="checkbox inline">
                    <input
                      type="checkbox"
                      :checked="row.locked"
                      :disabled="row.protected || planBusy"
                      @change="toggleLock(row.index)"
                    />
                    <span>{{ t('analysisView.planLockShort') }}</span>
                  </label>
                </td>
                <td class="muted small">
                  {{ row.protection_reason ?? row.speed_reason }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>

      <template v-if="plan || timeSpliceSelected">
        <div class="form-grid">
          <div class="field">
            <label for="plan-bgm-a">{{ t('analysisView.bgmA') }}</label>
            <div class="row">
              <input id="plan-bgm-a" v-model="bgmPathA" class="input mono" type="text" />
              <button class="btn btn-ghost btn-sm" type="button" @click="openBgmPicker('a')">
                {{ t('common.browse') }}
              </button>
            </div>
          </div>
          <div class="field">
            <label for="plan-bgm-b">{{ t('analysisView.bgmB') }}</label>
            <div class="row">
              <input id="plan-bgm-b" v-model="bgmPathB" class="input mono" type="text" />
              <button class="btn btn-ghost btn-sm" type="button" @click="openBgmPicker('b')">
                {{ t('common.browse') }}
              </button>
            </div>
          </div>
        </div>
        <p class="muted small">{{ t('analysisView.bgmHint') }}</p>
        <div class="row">
          <button
            v-if="!timeSpliceSelected"
            class="btn"
            type="button"
            :disabled="planBusy || !planDirty"
            @click="savePlan"
          >
            {{ t('analysisView.planSave') }}
          </button>
          <button
            class="btn btn-primary"
            type="button"
            :disabled="generating !== null || planBusy"
            @click="generateFullFromPlan"
          >
            {{ t('analysisView.planRender') }}
          </button>
        </div>
      </template>
    </section>

    <div class="split">
      <section class="card">
        <div class="card-head">
          <h2>{{ t('analysisView.segmentTitle') }}</h2>
          <span class="spacer" />
          <span class="faint">{{ segments.length }}</span>
        </div>

        <EmptyState
          v-if="!segments.length"
          icon="✦"
          :title="t('analysisView.empty')"
          :message="t('analysisView.emptyHint')"
        />
        <div v-else class="stack">
          <article v-for="segment in segments" :key="segment.id" class="card segment-card">
            <div class="card-head">
              <h3>{{ segment.title ?? segment.highlight_type }}</h3>
              <span class="spacer" />
              <StatusPill :label="`${Math.round(segment.score)}`" tone="warn" :dot="false" />
              <StatusPill
                :label="labels.highlightStatus(segment.status)"
                :tone="segment.status === 'ACCEPTED' ? 'ok' : segment.status === 'REJECTED' ? 'bad' : 'neutral'"
                :dot="false"
              />
            </div>
            <p class="faint">{{ segment.reason }}</p>
            <div class="detail-grid mt-4">
              <div class="field">
                <label :for="`start-${segment.id}`">{{ t('analysisView.start') }}</label>
                <input
                  :id="`start-${segment.id}`"
                  v-model="editFor(segment.id).start"
                  class="input"
                  type="number"
                  min="0"
                  step="0.5"
                />
              </div>
              <div class="field">
                <label :for="`end-${segment.id}`">{{ t('analysisView.end') }}</label>
                <input
                  :id="`end-${segment.id}`"
                  v-model="editFor(segment.id).end"
                  class="input"
                  type="number"
                  min="0"
                  step="0.5"
                />
              </div>
              <div class="kv">
                <dt>{{ t('analysisView.range') }}</dt>
                <dd class="mono">
                  {{ clock(segment.start_ms) }} – {{ clock(segment.end_ms) }} ·
                  {{ formatDuration(segment.duration_ms) }}
                </dd>
              </div>
              <div class="kv">
                <dt>{{ t('analysisView.eventsLinked') }}</dt>
                <dd class="faint">
                  {{ segment.event_ids.length }} {{ t('common.events') }}
                </dd>
              </div>
            </div>
            <div class="row mt-4">
              <button
                class="btn btn-sm"
                type="button"
                :disabled="savingId === segment.id"
                @click="saveSegment(segment)"
              >
                {{ t('analysisView.save') }}
              </button>
              <select
                v-model="shortOrientation"
                class="input btn-sm orientation"
                :aria-label="t('videosView.orientation')"
              >
                <option value="LANDSCAPE">{{ t('videosView.landscape') }}</option>
                <option value="PORTRAIT">{{ t('videosView.portrait') }}</option>
              </select>
              <button
                class="btn btn-ghost btn-sm"
                type="button"
                :disabled="generating === segment.id"
                @click="generateShort(segment)"
              >
                {{ generating === segment.id ? t('detail.generating') : t('detail.generateShort') }}
              </button>
              <button
                class="btn btn-ghost btn-sm"
                type="button"
                :disabled="savingId === segment.id"
                @click="saveSegment(segment, 'ACCEPTED')"
              >
                {{ t('analysisView.accept') }}
              </button>
              <button
                class="btn btn-ghost btn-sm"
                type="button"
                :disabled="savingId === segment.id"
                @click="saveSegment(segment, 'REJECTED')"
              >
                {{ t('analysisView.reject') }}
              </button>
            </div>
          </article>
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <h2>{{ t('analysisView.timeline') }}</h2>
          <span class="spacer" />
          <span class="faint">{{ timeline.length }}</span>
        </div>
        <EmptyState
          v-if="!timeline.length"
          icon="◇"
          :title="t('detail.noEvents')"
          :message="t('detail.noEventsHint')"
        />
        <div v-else class="timeline">
          <div v-for="event in timeline" :key="event.id" class="timeline-item">
            <div class="timeline-time">{{ clock(event.recording_time_ms) }}</div>
            <div class="timeline-rail">
              <span class="timeline-dot" :class="{ 'timeline-dot-key': event.is_key }" />
            </div>
            <div class="timeline-body">
              <strong>{{ labels.eventType(event.event_type) }}</strong>
              <span v-if="event.is_key" class="pill pill-warn" style="margin-left: 8px">
                {{ t('analysisView.keyEvent') }}
              </span>
              <span
                v-if="event.payload?.snapshot === true"
                class="pill pill-neutral snapshot-pill"
                :title="t('analysisView.snapshotHelp')"
              >
                {{ t('analysisView.snapshot') }}
              </span>
              <span class="pill pill-neutral evidence-pill" :title="t('analysisView.evidence')">
                {{ labels.evidence(event.evidence_level) }}
              </span>
              <span class="pill pill-neutral evidence-pill" :title="t('analysisView.verification')">
                {{ labels.verification(event.verification_status) }}
              </span>
              <div v-if="event.event_type === 'REWARD_CANDIDATES_SHOWN'" class="event-detail">
                <span class="faint">{{ t('analysisView.rewardCandidates') }}:</span>
                <span
                  v-for="(candidate, index) in rewardCandidates(event)"
                  :key="index"
                  class="candidate-chip"
                >
                  {{ candidate.name || candidate.card_id || '—' }}
                </span>
                <span class="faint">· {{ t('analysisView.selectionUnknown') }}</span>
              </div>
              <div v-else-if="event.event_type === 'COMBAT_DAMAGE_SUMMARY'" class="event-detail">
                {{ t('analysisView.healthChange') }}
                <strong>{{ signed(payloadNumber(event, 'local_hero_health_delta')) }}</strong>
                · {{ t('analysisView.armorChange') }}
                <strong>{{ signed(payloadNumber(event, 'local_hero_armor_delta')) }}</strong>
                <span v-if="event.payload?.damage_data_complete !== true" class="faint">
                  · {{ t('analysisView.damageIncomplete') }}
                </span>
                · <span class="faint">{{ t('analysisView.combatResultUnknown') }}</span>
              </div>
              <small class="faint" style="display: block">
                {{ formatTime(event.event_time) }} · {{ Math.round(event.confidence * 100) }}%
              </small>
            </div>
          </div>
        </div>
      </section>
    </div>
  </template>

  <FilePickerDialog
    :open="bgmPickerOpen"
    :title="t('filePicker.bgmTitle')"
    :extensions="'mp3,wav,m4a,aac,flac,ogg'"
    :initial-path="bgmPickerInitial"
    @close="bgmPickerOpen = false"
    @select="applyBgmPath"
  />
  <TimeSpliceDialog
    :open="timeSpliceOpen"
    :video-src="timeSpliceVideoSrc"
    :duration-ms="detail?.recording?.duration_ms ?? 0"
    :max-segments="timeSpliceMaxSegments"
    :default-gap-mode="timeSpliceDefaultGapMode"
    :default-gap-speed="timeSpliceDefaultGapSpeed"
    :busy="generating !== null"
    :error="timeSpliceError"
    @confirm="submitTimeSplice"
    @cancel="cancelTimeSplice"
  />
</template>

<style scoped>
.segment-card {
  padding: 16px;
}

.timeline-dot-key {
  background: var(--accent);
  box-shadow: 0 0 0 3px rgba(230, 168, 71, 0.18);
}

.snapshot-pill,
.evidence-pill {
  margin-left: 8px;
}

.event-detail {
  margin-top: 4px;
  font-size: 12px;
  color: var(--text-dim);
}

.candidate-chip {
  display: inline-block;
  margin: 0 4px;
  padding: 1px 7px;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text);
  background: var(--surface-2);
}

.plan-summary {
  gap: 18px;
  margin: 12px 0;
  font-size: 13px;
  color: var(--muted);
}

.plan-warnings {
  margin: 0 0 12px;
  padding-left: 18px;
  color: var(--red);
  font-size: 12px;
}

.plan-table {
  margin: 12px 0;
  max-height: 320px;
  overflow: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.plan-table .table th {
  position: sticky;
  top: 0;
}

.plan-table tr.selected {
  background: var(--accent-soft);
}

.plan-speed {
  width: 84px;
  padding: 4px 6px;
}

.small {
  font-size: 12px;
}
</style>

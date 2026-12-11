<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import PageHeader from '../components/PageHeader.vue'
import StatusPill from '../components/StatusPill.vue'
import EmptyState from '../components/EmptyState.vue'
import { ApiError, videoApi, analysisApi, sessionApi } from '../api'
import type { Analysis, GameEvent, Highlight, SessionDetail } from '../api/types'
import { useLabels } from '../i18n/labels'
import { formatDateTime, formatDuration, formatTime } from '../utils/format'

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
    syncEdits(nextAnalysis.highlights)
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('analysisView.loadFailed')
  } finally {
    loading.value = false
  }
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
</style>

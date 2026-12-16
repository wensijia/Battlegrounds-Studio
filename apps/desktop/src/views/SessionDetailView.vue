<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import EmptyState from '../components/EmptyState.vue'
import FilePickerDialog from '../components/FilePickerDialog.vue'
import PageHeader from '../components/PageHeader.vue'
import StatusPill from '../components/StatusPill.vue'
import TimeSpliceDialog from '../components/TimeSpliceDialog.vue'
import { ApiError, recordingApi, sessionApi, videoApi } from '../api'
import type {
  GameEvent,
  PlaybackPlan,
  SessionDetail,
  TimeSpliceSelection,
  VideoTemplateSummary,
} from '../api/types'
import { useLabels } from '../i18n/labels'
import {
  formatBytes,
  formatDateTime,
  formatDuration,
  formatPercent,
  formatTime,
} from '../utils/format'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const labels = useLabels()
const detail = ref<SessionDetail | null>(null)
const events = ref<GameEvent[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const expanded = ref<string | null>(null)
const deleting = ref(false)
const deleteOpen = ref(false)
const deleteFiles = ref(false)
const generating = ref(false)
const templates = ref<VideoTemplateSummary[]>([])
const templateId = ref('battlegrounds_full_replay')
const bgmPathA = ref('')
const bgmPathB = ref('')
const bgmPickerOpen = ref(false)
const bgmPickerTarget = ref<'a' | 'b'>('a')
const plan = ref<PlaybackPlan | null>(null)
const timeSpliceOpen = ref(false)
const timeSpliceError = ref<string | null>(null)

const selectedTemplate = computed(() =>
  templates.value.find((item) => item.id === templateId.value),
)

const timeSpliceMaxSegments = computed(() => selectedTemplate.value?.time_splice_max_segments ?? 8)
const timeSpliceDefaultGapMode = computed(
  () => selectedTemplate.value?.time_splice_default_gap_mode ?? 'FAST_FORWARD',
)
const timeSpliceDefaultGapSpeed = computed(
  () => selectedTemplate.value?.time_splice_default_gap_speed ?? 2,
)

function selectedBgmPaths(): string[] {
  return [bgmPathA.value.trim(), bgmPathB.value.trim()].filter(Boolean)
}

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

const sessionId = computed(() => String(route.params.id ?? ''))
const videoSrc = computed(() =>
  detail.value?.recording?.status === 'COMPLETED' &&
  detail.value.recording.file_exists &&
  !detail.value.recording.error_message
    ? recordingApi.fileUrl(detail.value.recording.id)
    : null,
)

function recordingTone(status: string): 'ok' | 'warn' | 'bad' | 'neutral' | 'info' {
  if (status === 'COMPLETED') return 'ok'
  if (status === 'RECORDING' || status === 'STARTING') return 'warn'
  if (status === 'FAILED') return 'bad'
  return 'neutral'
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const [nextDetail, nextEvents] = await Promise.all([
      sessionApi.get(sessionId.value),
      sessionApi.events(sessionId.value),
    ])
    detail.value = nextDetail
    events.value = nextEvents
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('detail.loadFailed')
  } finally {
    loading.value = false
  }
}

function toggleEvent(id: string): void {
  expanded.value = expanded.value === id ? null : id
}

function askDelete(): void {
  deleteFiles.value = false
  deleteOpen.value = true
}

function cancelDelete(): void {
  if (deleting.value) return
  deleteOpen.value = false
}

async function confirmDelete(): Promise<void> {
  deleting.value = true
  try {
    await sessionApi.remove(sessionId.value, deleteFiles.value)
    deleteOpen.value = false
    await router.push('/sessions')
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('sessions.deleteFailed')
  } finally {
    deleting.value = false
  }
}

async function submitFull(selection?: TimeSpliceSelection): Promise<void> {
  if (!detail.value) return
  generating.value = true
  error.value = null
  if (timeSpliceOpen.value) timeSpliceError.value = null
  try {
    await videoApi.create({
      session_id: detail.value.id,
      task_type: 'FULL_MATCH',
      orientation: 'LANDSCAPE',
      template_id: templateId.value,
      bgm_paths: selectedBgmPaths(),
      ...(selection ? { time_splice: selection } : {}),
    })
    timeSpliceOpen.value = false
    await router.push('/videos')
  } catch (err) {
    const message = err instanceof ApiError ? err.message : t('detail.generateFailed')
    error.value = message
    if (timeSpliceOpen.value) timeSpliceError.value = message
  } finally {
    generating.value = false
  }
}

async function generateFull(): Promise<void> {
  if (!detail.value) return
  if (selectedTemplate.value?.time_splice_enabled) {
    timeSpliceError.value = null
    timeSpliceOpen.value = true
    return
  }
  await submitFull()
}

async function confirmTimeSplice(selection: TimeSpliceSelection): Promise<void> {
  await submitFull(selection)
}

function cancelTimeSplice(): void {
  if (generating.value) return
  timeSpliceOpen.value = false
  timeSpliceError.value = null
}

async function loadTemplates(): Promise<void> {
  try {
    templates.value = await videoApi.templates()
    if (!templates.value.some((item) => item.id === templateId.value)) {
      templateId.value = templates.value[0]?.id ?? 'battlegrounds_full_replay'
    }
  } catch {
    // Template selection is optional; the built-in default still renders.
    templates.value = []
  }
}

async function loadPlan(): Promise<void> {
  if (selectedTemplate.value?.time_splice_enabled) {
    plan.value = null
    return
  }
  try {
    plan.value = await videoApi.playbackPlan(sessionId.value, templateId.value)
  } catch {
    plan.value = null
  }
}

watch(templateId, () => {
  if (detail.value) void loadPlan()
})

onMounted(() => {
  void load()
  void loadTemplates().then(() => loadPlan())
})
</script>

<template>
  <PageHeader
    :eyebrow="t('detail.eyebrow')"
    :title="detail ? formatDateTime(detail.started_at) : t('detail.loading')"
    :subtitle="sessionId"
  >
    <template #actions>
      <button class="btn btn-ghost" type="button" @click="router.push('/sessions')">
        {{ t('detail.allSessions') }}
      </button>
      <button
        class="btn btn-ghost"
        type="button"
        @click="router.push(`/sessions/${sessionId}/analysis`)"
      >
        {{ t('detail.openAnalysis') }}
      </button>
      <select
        v-if="detail?.recording?.status === 'COMPLETED' && templates.length > 0"
        v-model="templateId"
        class="select"
        style="width: auto"
        :aria-label="t('detail.template')"
        :title="t('detail.templateHint')"
      >
        <option v-for="item in templates" :key="item.id" :value="item.id">
          {{ item.name }}
        </option>
      </select>
      <span
        v-if="
          detail?.recording?.status === 'COMPLETED' &&
          selectedTemplate?.time_splice_enabled
        "
        class="muted small"
      >
        {{ t('detail.timeSpliceHint') }}
      </span>
      <span
        v-else-if="detail?.recording?.status === 'COMPLETED' && plan"
        class="muted small"
        :title="plan.stale ? t('detail.estimateStale') : t('detail.estimateHint')"
      >
        {{ t('detail.estimated', { duration: formatDuration(plan.output_duration_ms) }) }}
      </span>
      <button
        v-if="detail?.recording?.status === 'COMPLETED'"
        class="btn"
        type="button"
        :disabled="generating"
        @click="generateFull"
      >
        {{ generating ? t('detail.generating') : t('detail.generateFull') }}
      </button>
      <button class="btn" type="button" :disabled="loading" @click="load">
        {{ t('common.refresh') }}
      </button>
      <button class="btn btn-danger" type="button" :disabled="deleting" @click="askDelete">
        {{ t('common.delete') }}
      </button>
    </template>
  </PageHeader>

  <section
    v-if="detail?.recording?.status === 'COMPLETED'"
    class="card"
  >
    <div class="card-head">
      <h2>{{ t('detail.bgmTitle') }}</h2>
      <span class="muted small">{{ t('detail.bgmHint') }}</span>
    </div>
    <div class="form-grid">
      <div class="field">
        <label for="detail-bgm-a">{{ t('detail.bgmA') }}</label>
        <div class="row">
          <input id="detail-bgm-a" v-model="bgmPathA" class="input mono" type="text" />
          <button class="btn btn-ghost btn-sm" type="button" @click="openBgmPicker('a')">
            {{ t('common.browse') }}
          </button>
        </div>
      </div>
      <div class="field">
        <label for="detail-bgm-b">{{ t('detail.bgmB') }}</label>
        <div class="row">
          <input id="detail-bgm-b" v-model="bgmPathB" class="input mono" type="text" />
          <button class="btn btn-ghost btn-sm" type="button" @click="openBgmPicker('b')">
            {{ t('common.browse') }}
          </button>
        </div>
      </div>
    </div>
  </section>

  <div v-if="error" class="notice notice-error">{{ error }}</div>

  <div v-if="loading" class="stack">
    <div class="skeleton" style="height: 160px" />
    <div class="skeleton" style="height: 300px" />
  </div>

  <template v-else-if="detail">
    <section class="detail-grid">
      <div class="card">
        <div class="kv">
          <dt>{{ t('common.source') }}</dt>
          <dd>{{ labels.source(detail.source) }}</dd>
        </div>
      </div>
      <div class="card">
        <div class="kv">
          <dt>{{ t('common.confidence') }}</dt>
          <dd>{{ formatPercent(detail.confidence * 100) }}</dd>
        </div>
      </div>
      <div class="card">
        <div class="kv">
          <dt>{{ t('common.hero') }}</dt>
          <dd>
            {{ detail.hero_name ?? detail.hero_id ?? t('common.notIdentified') }}
            <span
              v-if="detail.hero_name && detail.hero_id"
              class="faint mono hero-id"
              :title="detail.hero_id"
            >
              · {{ detail.hero_id }}
            </span>
          </dd>
        </div>
      </div>
      <div class="card">
        <div class="kv">
          <dt>{{ t('common.duration') }}</dt>
          <dd>
            {{
              detail.ended_at
                ? formatDuration(
                    new Date(detail.ended_at).getTime() - new Date(detail.started_at).getTime(),
                  )
                : t('common.inProgress')
            }}
          </dd>
        </div>
      </div>
      <div class="card">
        <div class="kv">
          <dt>{{ t('detail.eventsCount') }}</dt>
          <dd>{{ Object.values(detail.event_counts).reduce((a, b) => a + b, 0) }}</dd>
        </div>
      </div>
      <div class="card">
        <div class="kv">
          <dt>{{ t('common.recording') }}</dt>
          <dd>
            <StatusPill
              :label="labels.recordingStatus(detail.recording_status)"
              :tone="recordingTone(detail.recording_status)"
            />
          </dd>
        </div>
      </div>
    </section>

    <div class="split">
      <section class="card">
        <div class="card-head">
          <h2>{{ t('common.recording') }}</h2>
          <span class="spacer" />
          <StatusPill
            v-if="detail.recording"
            :label="labels.source(detail.recording.source)"
            tone="info"
            :dot="false"
          />
        </div>

        <EmptyState
          v-if="!detail.recording"
          icon="▶"
          :title="t('detail.noRecording')"
          :message="t('detail.noRecordingHint')"
        />
        <template v-else>
          <video
            v-if="videoSrc"
            class="player"
            :src="videoSrc"
            controls
            preload="metadata"
          />
          <div v-else class="notice notice-warn mt-4">
            {{
              detail.recording.status === 'COMPLETED' && !detail.recording.file_exists
                ? t('detail.fileMissing')
                : t('detail.notFinalized', {
                    status: labels.recordingStatus(detail.recording.status),
                  })
            }}
          </div>
          <div class="detail-grid mt-4">
            <div class="kv">
              <dt>{{ t('common.duration') }}</dt>
              <dd>{{ formatDuration(detail.recording.duration_ms) }}</dd>
            </div>
            <div class="kv">
              <dt>{{ t('common.size') }}</dt>
              <dd>{{ formatBytes(detail.recording.file_size) }}</dd>
            </div>
            <div class="kv">
              <dt>{{ t('detail.codec') }}</dt>
              <dd>{{ detail.recording.codec ?? '—' }}</dd>
            </div>
            <div class="kv">
              <dt>{{ t('detail.resolution') }}</dt>
              <dd>{{ detail.recording.resolution ?? '—' }}</dd>
            </div>
            <div class="kv">
              <dt>{{ t('detail.fps') }}</dt>
              <dd>{{ detail.recording.fps ?? '—' }}</dd>
            </div>
            <div class="kv">
              <dt>{{ t('common.status') }}</dt>
              <dd>{{ labels.recordingStatus(detail.recording.status) }}</dd>
            </div>
          </div>
          <div v-if="detail.recording.error_message" class="notice notice-error mt-4">
            {{ detail.recording.error_message }}
          </div>
        </template>
      </section>

      <section class="card">
        <div class="card-head">
          <h2>{{ t('detail.timeline') }}</h2>
          <span class="spacer" />
          <span class="faint">{{ t('detail.parsed', { count: events.length }) }}</span>
        </div>

        <div v-if="detail.event_counts" class="row mt-0" style="margin-bottom: 14px">
          <span
            v-for="(count, key) in detail.event_counts"
            :key="key"
            class="pill pill-neutral"
            style="text-transform: none"
          >
            {{ labels.eventType(String(key)) }} · {{ count }}
          </span>
        </div>

        <EmptyState
          v-if="!events.length"
          icon="◇"
          :title="t('detail.noEvents')"
          :message="t('detail.noEventsHint')"
        />
        <div v-else class="timeline">
          <div v-for="event in events" :key="event.id" class="timeline-item">
            <div class="timeline-time">{{ formatTime(event.event_time) }}</div>
            <div class="timeline-rail"><span class="timeline-dot" /></div>
            <div class="timeline-body">
              <button
                class="btn btn-ghost btn-sm"
                type="button"
                style="padding: 0; height: auto; justify-content: flex-start"
                @click="toggleEvent(event.id)"
              >
                {{ labels.eventType(event.event_type) }}
                <span class="faint">· {{ formatPercent(event.confidence * 100) }}</span>
              </button>
              <small v-if="expanded === event.id" style="display: block; white-space: pre-wrap">
                {{ JSON.stringify(event.payload, null, 2) }}
              </small>
            </div>
          </div>
        </div>
      </section>
    </div>
  </template>

  <ConfirmDialog
    :open="deleteOpen"
    :title="t('sessions.deleteTitle')"
    :message="t('sessions.deleteMessage')"
    :cancel-label="t('common.cancel')"
    :confirm-label="deleting ? t('sessions.deleting') : t('common.delete')"
    :busy="deleting"
    @cancel="cancelDelete"
    @confirm="confirmDelete"
  >
    <label v-if="detail?.recording?.status === 'COMPLETED'" class="checkbox checkbox-danger">
      <input v-model="deleteFiles" type="checkbox" :disabled="deleting" />
      <span>
        {{ t('sessions.deleteFiles') }}
        <small>{{ t('sessions.deleteFilesHint') }}</small>
      </span>
    </label>
  </ConfirmDialog>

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
    :video-src="videoSrc ?? ''"
    :duration-ms="detail?.recording?.duration_ms ?? 0"
    :max-segments="timeSpliceMaxSegments"
    :default-gap-mode="timeSpliceDefaultGapMode"
    :default-gap-speed="timeSpliceDefaultGapSpeed"
    :busy="generating"
    :error="timeSpliceError"
    @confirm="confirmTimeSplice"
    @cancel="cancelTimeSplice"
  />
</template>

<style scoped>
.hero-id {
  display: block;
  max-width: 100%;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
</style>

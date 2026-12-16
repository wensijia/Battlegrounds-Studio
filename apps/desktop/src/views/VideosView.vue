<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EmptyState from '../components/EmptyState.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import PageHeader from '../components/PageHeader.vue'
import StatCard from '../components/StatCard.vue'
import StatusPill from '../components/StatusPill.vue'
import TimeSpliceDialog from '../components/TimeSpliceDialog.vue'
import { ApiError, recordingApi, sessionApi, videoApi } from '../api'
import type {
  TimeSpliceSelection,
  VideoAsset,
  VideoTask,
  VideoTemplateSummary,
} from '../api/types'
import { useLabels } from '../i18n/labels'
import { formatBytes, formatDateTime, formatDuration, formatTime } from '../utils/format'

const router = useRouter()
const { t } = useI18n()
const labels = useLabels()
const assets = ref<VideoAsset[]>([])
const tasks = ref<VideoTask[]>([])
const templates = ref<VideoTemplateSummary[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const warning = ref<string | null>(null)
const acting = ref<string | null>(null)
const pendingDelete = ref<VideoAsset | null>(null)
const deleteOpen = ref(false)
const deleteFiles = ref(false)
const deleting = ref<string | null>(null)
const spliceOpen = ref(false)
const spliceBusy = ref(false)
const spliceError = ref<string | null>(null)
const spliceVideoSrc = ref('')
const spliceDurationMs = ref(0)
const pendingRerender = ref<{
  sessionId: string
  templateId: string
  assetId: string
} | null>(null)
let timer: ReturnType<typeof setInterval> | null = null

const activeTasks = computed(() =>
  tasks.value.filter((task) => task.status === 'QUEUED' || task.status === 'RUNNING'),
)
const storageBytes = computed(() =>
  assets.value.reduce((total, asset) => total + (asset.file_size ?? 0), 0),
)
const spliceTemplate = computed(() =>
  pendingRerender.value
    ? templates.value.find((item) => item.id === pendingRerender.value?.templateId)
    : undefined,
)
const spliceMaxSegments = computed(() => spliceTemplate.value?.time_splice_max_segments ?? 8)
const spliceDefaultGapMode = computed(
  () => spliceTemplate.value?.time_splice_default_gap_mode ?? 'FAST_FORWARD',
)
const spliceDefaultGapSpeed = computed(
  () => spliceTemplate.value?.time_splice_default_gap_speed ?? 2,
)

function templateLabel(templateId: string | null | undefined): string {
  if (!templateId) return '—'
  const template = templates.value.find((item) => item.id === templateId)
  return template ? `${template.name} · v${template.version}` : templateId
}

async function load(quiet = false): Promise<void> {
  if (!quiet) loading.value = true
  try {
    const [nextAssets, nextTasks, nextTemplates] = await Promise.all([
      videoApi.assets(),
      videoApi.tasks(),
      videoApi.templates(),
    ])
    assets.value = nextAssets
    tasks.value = nextTasks.items
    templates.value = nextTemplates
    error.value = null
  } catch (err) {
    if (!quiet) error.value = err instanceof ApiError ? err.message : t('videosView.loadFailed')
  } finally {
    loading.value = false
  }
}

function taskTone(status: string): 'ok' | 'warn' | 'bad' | 'neutral' | 'info' {
  if (status === 'COMPLETED') return 'ok'
  if (status === 'RUNNING' || status === 'QUEUED') return 'warn'
  if (status === 'FAILED') return 'bad'
  return 'neutral'
}

function progressPercent(task: VideoTask): number {
  return Math.round(Math.min(1, Math.max(0, task.progress)) * 100)
}

function detailText(task: VideoTask): string {
  if (task.error_code === 'QUALITY_CHECK_FAILED' && task.error_message) {
    return t('videosView.qcFailed', {
      detail: task.error_message.replace(/^QC failed:\s*/, ''),
    })
  }
  if (task.error_message) return task.error_message
  if (task.status === 'COMPLETED') return t('videosView.done')
  return labels.videoProgress(task.progress_message)
}

function templateSpeedLabel(tpl: VideoTemplateSummary): string {
  if (tpl.time_splice_enabled) {
    return t('videosView.speedTimeSplice', { count: tpl.time_splice_max_segments })
  }
  if (tpl.speed_uniform_enabled) {
    return t('videosView.speedUniform', { speed: tpl.speed_uniform_speed })
  }
  if (!tpl.speed_enabled) return t('videosView.speedOff')
  if (tpl.speed_strategy === 'TARGET_DURATION' && tpl.target_duration_ms) {
    return t('videosView.speedTarget', {
      duration: formatDuration(tpl.target_duration_ms),
    })
  }
  return t('videosView.speedOn')
}

function estimatedOutput(task: VideoTask): string | null {
  const snapshot = task.timeline_json?.speed_plan as
    | { output_duration_ms?: number }
    | undefined
  const value = snapshot?.output_duration_ms
  return typeof value === 'number' ? formatDuration(value) : null
}

async function retry(task: VideoTask): Promise<void> {
  acting.value = task.id
  try {
    await videoApi.retry(task.id)
    await load(true)
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('videosView.actionFailed')
  } finally {
    acting.value = null
  }
}

async function cancel(task: VideoTask): Promise<void> {
  acting.value = task.id
  try {
    await videoApi.cancel(task.id)
    await load(true)
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('videosView.actionFailed')
  } finally {
    acting.value = null
  }
}

async function createRerender(
  sessionId: string,
  templateId: string,
  selection?: TimeSpliceSelection,
): Promise<string | null> {
  try {
    await videoApi.create({
      session_id: sessionId,
      task_type: 'FULL_MATCH',
      orientation: 'LANDSCAPE',
      template_id: templateId,
      force: true,
      ...(selection ? { time_splice: selection } : {}),
    })
    return null
  } catch (err) {
    return err instanceof ApiError ? err.message : t('videosView.actionFailed')
  }
}

async function rerender(asset: VideoAsset): Promise<void> {
  if (!asset.session_id) return
  const templateId = asset.template_id ?? 'battlegrounds_full_replay'
  const template = templates.value.find((item) => item.id === templateId)
  if (template?.time_splice_enabled) {
    acting.value = asset.id
    error.value = null
    spliceError.value = null
    try {
      const detail = await sessionApi.get(asset.session_id)
      const recording = detail.recording
      spliceVideoSrc.value =
        recording &&
        recording.status === 'COMPLETED' &&
        recording.file_exists &&
        !recording.error_message
          ? recordingApi.fileUrl(recording.id)
          : ''
      spliceDurationMs.value = recording?.duration_ms ?? 0
      pendingRerender.value = {
        sessionId: asset.session_id,
        templateId,
        assetId: asset.id,
      }
      spliceOpen.value = true
    } catch (err) {
      error.value = err instanceof ApiError ? err.message : t('videosView.actionFailed')
    } finally {
      acting.value = null
    }
    return
  }
  acting.value = asset.id
  error.value = null
  try {
    const message = await createRerender(asset.session_id, templateId)
    if (message) error.value = message
    else await load(true)
  } finally {
    acting.value = null
  }
}

async function confirmRerenderSplice(selection: TimeSpliceSelection): Promise<void> {
  const pending = pendingRerender.value
  if (!pending) return
  spliceBusy.value = true
  spliceError.value = null
  error.value = null
  try {
    const message = await createRerender(
      pending.sessionId,
      pending.templateId,
      selection,
    )
    if (message) {
      spliceError.value = message
      error.value = message
    } else {
      spliceOpen.value = false
      pendingRerender.value = null
      await load(true)
    }
  } finally {
    spliceBusy.value = false
  }
}

function cancelRerenderSplice(): void {
  if (spliceBusy.value) return
  spliceOpen.value = false
  spliceError.value = null
  pendingRerender.value = null
}

function askDelete(asset: VideoAsset): void {
  pendingDelete.value = asset
  deleteFiles.value = false
  deleteOpen.value = true
}

function cancelDelete(): void {
  if (deleting.value) return
  deleteOpen.value = false
  pendingDelete.value = null
}

async function confirmDelete(): Promise<void> {
  const asset = pendingDelete.value
  if (!asset) return
  deleting.value = asset.id
  error.value = null
  warning.value = null
  try {
    const result = await videoApi.remove(asset.id, deleteFiles.value)
    if (result.file_errors.length > 0) {
      warning.value = t('videosView.deleteFileErrors', {
        errors: result.file_errors.join('; '),
      })
    }
    deleteOpen.value = false
    pendingDelete.value = null
    await load(true)
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('videosView.actionFailed')
  } finally {
    deleting.value = null
  }
}

onMounted(() => {
  void load()
  timer = setInterval(() => {
    if (activeTasks.value.length > 0) void load(true)
  }, 2500)
})

onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})
</script>

<template>
  <PageHeader
    :eyebrow="t('videosView.eyebrow')"
    :title="t('videosView.title')"
    :subtitle="t('videosView.subtitle')"
  >
    <template #actions>
      <button class="btn btn-ghost" type="button" :disabled="loading" @click="load()">
        {{ t('common.refresh') }}
      </button>
    </template>
  </PageHeader>

  <div v-if="error" class="notice notice-error">{{ error }}</div>
  <div v-if="warning" class="notice notice-warn">{{ warning }}</div>

  <section class="stat-grid">
    <StatCard :label="t('videosView.assets')" :value="assets.length" />
    <StatCard :label="t('videosView.rendering')" :value="activeTasks.length" />
    <StatCard :label="t('videosView.storage')" :value="formatBytes(storageBytes)" />
    <StatCard
      :label="t('videosView.lastRender')"
      :value="assets[0] ? formatTime(assets[0].created_at) : '—'"
      :hint="assets[0] ? formatDateTime(assets[0].created_at) : undefined"
    />
  </section>

  <section class="card">
    <div class="card-head">
      <h2>{{ t('videosView.templatesTitle') }}</h2>
      <span class="muted">{{ t('videosView.templatesHint') }}</span>
    </div>
    <div v-if="templates.length > 0" class="template-grid">
      <article v-for="tpl in templates" :key="tpl.id" class="template-card">
        <div class="row spread">
          <strong>{{ tpl.name }}</strong>
          <StatusPill
            :label="tpl.is_override ? t('videosView.override') : t('videosView.builtin')"
            :tone="tpl.is_override ? 'info' : 'neutral'"
          />
        </div>
        <div class="muted mono">{{ tpl.id }} · v{{ tpl.version }}</div>
        <p class="muted small">{{ tpl.description }}</p>
        <div class="template-facts muted small">
          <span>{{ t('videosView.opening') }} {{ formatDuration(tpl.opening_ms) }}</span>
          <span>{{ t('videosView.interaction') }} {{ formatDuration(tpl.interaction_ms) }}</span>
          <span>{{ t('videosView.outro') }} {{ formatDuration(tpl.outro_ms) }}</span>
          <span v-if="tpl.time_splice_enabled || tpl.speed_enabled || tpl.speed_uniform_enabled">{{ templateSpeedLabel(tpl) }}</span>
          <span>{{ tpl.fps }} fps</span>
          <span>{{ tpl.target_lufs }} LUFS · {{ tpl.true_peak_db }} dBTP</span>
        </div>
      </article>
    </div>
    <EmptyState
      v-else
      :title="t('videosView.noTemplates')"
      :description="t('videosView.noTemplatesHint')"
    />
  </section>

  <section class="card">
    <div class="card-head">
      <h2>{{ t('videosView.assetsTitle') }}</h2>
      <span class="muted">{{ t('videosView.localOnly') }}</span>
    </div>
    <div v-if="loading" class="stack">
      <div class="skeleton" style="height: 180px" />
    </div>
    <EmptyState
      v-else-if="assets.length === 0"
      :title="t('videosView.emptyTitle')"
      :description="t('videosView.emptyHint')"
    />
    <div v-else class="recording-grid">
      <article v-for="asset in assets" :key="asset.id" class="card recording-card">
        <video
          v-if="asset.file_exists"
          :class="{ portrait: asset.orientation === 'PORTRAIT' }"
          :src="videoApi.fileUrl(asset.id)"
          :poster="asset.cover_exists ? videoApi.coverUrl(asset.id) : undefined"
          controls
          preload="metadata"
        />
        <div v-else class="video-missing">{{ t('videosView.fileMissing') }}</div>
        <div class="recording-card-body">
          <div class="row spread">
            <StatusPill
              :label="asset.quality_status ?? '—'"
              :tone="asset.quality_status === 'PASS' ? 'ok' : 'warn'"
            />
            <span class="muted">{{ asset.resolution ?? '—' }}</span>
          </div>
          <strong>{{ asset.title ?? t('videosView.untitled') }}</strong>
          <span class="muted">
            {{ asset.video_type === 'SHORT' ? t('videosView.short') : t('videosView.full') }}
            · {{ asset.orientation === 'PORTRAIT' ? t('videosView.portrait') : t('videosView.landscape') }}
            <template v-if="asset.duration_ms"> · {{ formatDuration(asset.duration_ms) }}</template>
            <template v-if="asset.file_size"> · {{ formatBytes(asset.file_size) }}</template>
          </span>
          <span class="muted small">{{ t('videosView.template') }}: {{ templateLabel(asset.template_id) }}</span>
          <div class="row">
            <button
              v-if="asset.session_id"
              class="btn btn-ghost btn-sm"
              type="button"
              @click="router.push(`/sessions/${asset.session_id}`)"
            >
              {{ t('videosView.openSession') }}
            </button>
            <button
              v-if="asset.video_type === 'FULL_MATCH' && asset.session_id"
              class="btn btn-ghost btn-sm"
              type="button"
              :disabled="acting === asset.id || spliceBusy"
              :title="t('videosView.rerenderHint')"
              @click="rerender(asset)"
            >
              {{ t('videosView.rerender') }}
            </button>
            <button
              class="btn btn-ghost btn-sm btn-danger-ghost"
              type="button"
              :disabled="deleting === asset.id"
              @click="askDelete(asset)"
            >
              {{ t('common.delete') }}
            </button>
            <span class="muted">{{ formatDateTime(asset.created_at) }}</span>
          </div>
        </div>
      </article>
    </div>
  </section>

  <section class="card">
    <div class="card-head">
      <h2>{{ t('videosView.tasksTitle') }}</h2>
      <span class="muted">{{ t('videosView.retrySafe') }}</span>
    </div>
    <EmptyState
      v-if="tasks.length === 0"
      :title="t('videosView.noTasks')"
      :description="t('videosView.noTasksHint')"
    />
    <div v-else class="table-wrap">
      <table class="table">
        <thead>
          <tr>
            <th>{{ t('videosView.type') }}</th>
            <th>{{ t('videosView.task') }}</th>
            <th>{{ t('videosView.status') }}</th>
            <th class="num">{{ t('videosView.progress') }}</th>
            <th>{{ t('videosView.detail') }}</th>
            <th class="actions">{{ t('common.actions') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="task in tasks" :key="task.id">
            <td>
              {{ task.task_type === 'SHORT' ? t('videosView.short') : t('videosView.full') }}
              <span class="muted">· {{ task.orientation === 'PORTRAIT' ? t('videosView.portrait') : t('videosView.landscape') }}</span>
            </td>
            <td>
              <button class="link" type="button" @click="router.push(`/sessions/${task.session_id}`)">
                {{ task.session_id }}
              </button>
              <div class="muted mono">{{ task.id }}</div>
            </td>
            <td>
              <StatusPill :label="labels.taskStatus(task.status)" :tone="taskTone(task.status)" />
            </td>
            <td class="num">{{ progressPercent(task) }}%</td>
            <td>
              <div class="progress-track"><span :style="{ width: `${progressPercent(task)}%` }" /></div>
              <div class="muted small">{{ detailText(task) }}</div>
              <div v-if="estimatedOutput(task)" class="muted small">
                {{ t('videosView.estimated') }} {{ estimatedOutput(task) }}
              </div>
            </td>
            <td class="actions">
              <button
                v-if="task.status === 'FAILED' || task.status === 'CANCELLED'"
                class="btn btn-ghost btn-sm"
                type="button"
                :disabled="acting === task.id"
                @click="retry(task)"
              >
                {{ t('videosView.retry') }}
              </button>
              <button
                v-if="task.status === 'QUEUED' || task.status === 'RUNNING'"
                class="btn btn-ghost btn-sm"
                type="button"
                :disabled="acting === task.id"
                @click="cancel(task)"
              >
                {{ t('videosView.cancel') }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>

  <ConfirmDialog
    :open="deleteOpen"
    :title="t('videosView.deleteTitle')"
    :message="t('videosView.deleteMessage')"
    :cancel-label="t('common.cancel')"
    :confirm-label="deleting ? t('videosView.deleting') : t('common.delete')"
    :busy="Boolean(deleting)"
    @cancel="cancelDelete"
    @confirm="confirmDelete"
  >
    <label class="checkbox checkbox-danger">
      <input v-model="deleteFiles" type="checkbox" :disabled="Boolean(deleting)" />
      <span>
        {{ t('videosView.deleteFiles') }}
        <small>{{ t('videosView.deleteFilesHint') }}</small>
      </span>
    </label>
  </ConfirmDialog>
  <TimeSpliceDialog
    :open="spliceOpen"
    :video-src="spliceVideoSrc"
    :duration-ms="spliceDurationMs"
    :max-segments="spliceMaxSegments"
    :default-gap-mode="spliceDefaultGapMode"
    :default-gap-speed="spliceDefaultGapSpeed"
    :busy="spliceBusy"
    :error="spliceError"
    @confirm="confirmRerenderSplice"
    @cancel="cancelRerenderSplice"
  />
</template>

<style scoped>
.btn-danger-ghost {
  color: #ffb3b3;
}
.video-missing {
  display: grid;
  place-items: center;
  height: 180px;
  background: #000;
  color: var(--muted);
  font-size: 13px;
}
.progress-track {
  width: 160px;
  height: 6px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.08);
  overflow: hidden;
}
.progress-track span {
  display: block;
  height: 100%;
  background: linear-gradient(90deg, #e8a33d, #f4c36a);
}
.small { font-size: 12px; }.mono { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 11px; }
.link { background: none; border: 0; padding: 0; color: var(--accent); cursor: pointer; }
.template-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 16px;
}
.template-card {
  display: grid;
  gap: 8px;
  padding: 16px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.02);
}
.template-facts {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  padding-top: 6px;
  border-top: 1px solid rgba(255, 255, 255, 0.06);
}
</style>

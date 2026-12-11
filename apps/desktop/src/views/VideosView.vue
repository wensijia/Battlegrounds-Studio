<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EmptyState from '../components/EmptyState.vue'
import PageHeader from '../components/PageHeader.vue'
import StatCard from '../components/StatCard.vue'
import StatusPill from '../components/StatusPill.vue'
import { ApiError, videoApi } from '../api'
import type { VideoAsset, VideoTask } from '../api/types'
import { useLabels } from '../i18n/labels'
import { formatBytes, formatDateTime, formatDuration, formatTime } from '../utils/format'

const router = useRouter()
const { t } = useI18n()
const labels = useLabels()
const assets = ref<VideoAsset[]>([])
const tasks = ref<VideoTask[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const acting = ref<string | null>(null)
let timer: ReturnType<typeof setInterval> | null = null

const activeTasks = computed(() =>
  tasks.value.filter((task) => task.status === 'QUEUED' || task.status === 'RUNNING'),
)
const storageBytes = computed(() =>
  assets.value.reduce((total, asset) => total + (asset.file_size ?? 0), 0),
)

async function load(quiet = false): Promise<void> {
  if (!quiet) loading.value = true
  try {
    const [nextAssets, nextTasks] = await Promise.all([
      videoApi.assets(),
      videoApi.tasks(),
    ])
    assets.value = nextAssets
    tasks.value = nextTasks.items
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
          <div class="row">
            <button
              v-if="asset.session_id"
              class="btn btn-ghost btn-sm"
              type="button"
              @click="router.push(`/sessions/${asset.session_id}`)"
            >
              {{ t('videosView.openSession') }}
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
              <div class="muted small">
                {{ task.error_message ?? (task.status === 'COMPLETED' ? t('videosView.done') : task.progress_message) ?? '—' }}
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
</template>

<style scoped>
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
.small { font-size: 12px; }
.mono { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 11px; }
.link { background: none; border: 0; padding: 0; color: var(--accent); cursor: pointer; }
</style>

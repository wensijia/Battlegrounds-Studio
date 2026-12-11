<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EmptyState from '../components/EmptyState.vue'
import PageHeader from '../components/PageHeader.vue'
import StatusPill from '../components/StatusPill.vue'
import { ApiError, recordingApi } from '../api'
import type { Recording } from '../api/types'
import { useLabels } from '../i18n/labels'
import { formatBytes, formatDateTime, formatDuration } from '../utils/format'

const router = useRouter()
const { t } = useI18n()
const labels = useLabels()
const recordings = ref<Recording[]>([])
const total = ref(0)
const loading = ref(true)
const error = ref<string | null>(null)
const copied = ref<string | null>(null)

function recordingTone(status: string): 'ok' | 'warn' | 'bad' | 'neutral' | 'info' {
  if (status === 'COMPLETED') return 'ok'
  if (status === 'RECORDING' || status === 'STARTING') return 'warn'
  if (status === 'FAILED') return 'bad'
  if (status === 'UNAVAILABLE') return 'neutral'
  return 'info'
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const result = await recordingApi.list({ limit: 100 })
    recordings.value = result.items
    total.value = result.total
  } catch (err) {
    error.value =
      err instanceof ApiError
        ? err.code === 'NO_ACTIVE_PROFILE'
          ? t('sessions.noProfile')
          : err.message
        : t('recordings.loadFailed')
  } finally {
    loading.value = false
  }
}

async function copyPath(recording: Recording): Promise<void> {
  const path = recording.output_path ?? recording.source_path
  if (!path) return
  try {
    await navigator.clipboard.writeText(path)
    copied.value = recording.id
    setTimeout(() => {
      copied.value = null
    }, 1600)
  } catch {
    copied.value = null
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <PageHeader
    :eyebrow="t('recordings.eyebrow')"
    :title="t('recordings.title')"
    :subtitle="t('recordings.subtitle')"
  >
    <template #actions>
      <button class="btn" type="button" :disabled="loading" @click="load">
        {{ t('common.refresh') }}
      </button>
    </template>
  </PageHeader>

  <div v-if="error" class="notice notice-error">{{ error }}</div>

  <div v-if="loading" class="recording-grid">
    <div v-for="n in 4" :key="n" class="skeleton" style="height: 260px" />
  </div>

  <EmptyState
    v-else-if="!recordings.length"
    icon="▶"
    :title="t('recordings.empty')"
    :message="t('recordings.emptyHint')"
  >
    <template #action>
      <button class="btn mt-4" type="button" @click="router.push('/settings')">
        {{ t('recordings.checkObs') }}
      </button>
    </template>
  </EmptyState>

  <template v-else>
    <div class="row" style="justify-content: space-between">
      <span class="faint">
        {{ t('recordings.shownOf', { shown: recordings.length, total }) }}
      </span>
      <span class="faint">{{ t('recordings.servedBy') }}</span>
    </div>

    <div class="recording-grid">
      <article v-for="recording in recordings" :key="recording.id" class="card recording-card">
        <video
          v-if="recording.status === 'COMPLETED' && recording.file_exists"
          :src="recordingApi.fileUrl(recording.id)"
          controls
          preload="metadata"
        />
        <div v-else class="empty" style="border: none; border-radius: 0; padding: 26px">
          <div class="empty-icon">◌</div>
          <strong>{{ labels.recordingStatus(recording.status) }}</strong>
          <span class="faint">{{ recording.error_message ?? (recording.file_exists ? t('recordings.notReady') : t('recordings.fileMissing')) }}</span>
        </div>

        <div class="recording-card-body">
          <div class="row" style="justify-content: space-between">
            <StatusPill
              :label="labels.recordingStatus(recording.status)"
              :tone="recordingTone(recording.status)"
            />
            <span class="faint mono">{{ recording.resolution ?? '—' }}</span>
          </div>
          <div class="row" style="gap: 14px">
            <span class="muted">{{ formatDuration(recording.duration_ms) }}</span>
            <span class="faint">·</span>
            <span class="muted">{{ formatBytes(recording.file_size) }}</span>
            <span class="faint">·</span>
            <span class="faint">
              {{ recording.fps ? `${recording.fps} fps` : labels.source(recording.source) }}
            </span>
          </div>
          <div class="faint">{{ formatDateTime(recording.started_at) }}</div>
          <div class="faint mono" style="word-break: break-all">
            {{ recording.output_path ?? recording.source_path ?? t('common.noPath') }}
          </div>
          <div class="row" style="margin-top: 4px">
            <button
              class="btn btn-sm"
              type="button"
              @click="router.push({ name: 'session-detail', params: { id: recording.session_id } })"
            >
              {{ t('common.openSession') }}
            </button>
            <button class="btn btn-sm btn-ghost" type="button" @click="copyPath(recording)">
              {{ copied === recording.id ? t('common.copied') : t('common.copyPath') }}
            </button>
          </div>
        </div>
      </article>
    </div>
  </template>
</template>

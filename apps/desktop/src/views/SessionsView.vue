<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import EmptyState from '../components/EmptyState.vue'
import PageHeader from '../components/PageHeader.vue'
import StatusPill from '../components/StatusPill.vue'
import { ApiError, sessionApi } from '../api'
import type { SessionSummary } from '../api/types'
import { useLabels } from '../i18n/labels'
import { formatDateTime, formatPercent } from '../utils/format'

const router = useRouter()
const { t } = useI18n()
const labels = useLabels()
const sessions = ref<SessionSummary[]>([])
const total = ref(0)
const loading = ref(true)
const error = ref<string | null>(null)
const filter = ref('')
const PAGE_SIZES = [25, 50, 100]
const PAGE_SIZE_KEY = 'bgs.sessionPageSize'
const pageSize = ref(readPageSize())
const page = ref(0)
const deleting = ref<string | null>(null)
const pendingDelete = ref<SessionSummary | null>(null)
const deleteOpen = ref(false)
const deleteFiles = ref(false)

function readPageSize(): number {
  try {
    const stored = Number(window.localStorage.getItem(PAGE_SIZE_KEY))
    if (PAGE_SIZES.includes(stored)) return stored
  } catch {
    // Storage may be unavailable; fall back to the default page size.
  }
  return 25
}

const statusOptions = ['COMPLETED', 'RECORDING', 'FAILED', 'INTERRUPTED', 'UNAVAILABLE']

const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const rangeLabel = computed(() => {
  if (!total.value) return t('sessions.noSessions')
  const start = page.value * pageSize.value + 1
  const end = Math.min((page.value + 1) * pageSize.value, total.value)
  return t('sessions.range', { start, end, total: total.value })
})

function recordingTone(status: string): 'ok' | 'warn' | 'bad' | 'neutral' | 'info' {
  if (status === 'COMPLETED') return 'ok'
  if (status === 'RECORDING' || status === 'STARTING') return 'warn'
  if (status === 'FAILED') return 'bad'
  if (status === 'UNAVAILABLE') return 'neutral'
  return 'info'
}

function sourceTone(source: string): 'ok' | 'warn' | 'neutral' {
  if (source === 'LOG') return 'ok'
  if (source === 'PROCESS_FALLBACK') return 'warn'
  return 'neutral'
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const result = await sessionApi.list({
      limit: pageSize.value,
      offset: page.value * pageSize.value,
      recording_status: filter.value || undefined,
    })
    sessions.value = result.items
    total.value = result.total
  } catch (err) {
    error.value =
      err instanceof ApiError
        ? err.code === 'NO_ACTIVE_PROFILE'
          ? t('sessions.noProfile')
          : err.message
        : t('sessions.loadFailed')
  } finally {
    loading.value = false
  }
}

function changeFilter(value: string): void {
  filter.value = value
  page.value = 0
  void load()
}

function changePage(delta: number): void {
  const next = Math.min(Math.max(page.value + delta, 0), pageCount.value - 1)
  if (next === page.value) return
  page.value = next
  void load()
}

function changePageSize(value: string): void {
  const size = Number(value)
  if (!PAGE_SIZES.includes(size) || size === pageSize.value) return
  pageSize.value = size
  page.value = 0
  try {
    window.localStorage.setItem(PAGE_SIZE_KEY, String(size))
  } catch {
    // Persisting the preference is best-effort.
  }
  void load()
}

function openSession(session: SessionSummary): void {
  void router.push({ name: 'session-detail', params: { id: session.id } })
}

function askDelete(session: SessionSummary): void {
  pendingDelete.value = session
  deleteFiles.value = false
  deleteOpen.value = true
}

function cancelDelete(): void {
  if (deleting.value) return
  deleteOpen.value = false
  pendingDelete.value = null
}

async function confirmDelete(): Promise<void> {
  const session = pendingDelete.value
  if (!session) return
  deleting.value = session.id
  error.value = null
  try {
    await sessionApi.remove(session.id, deleteFiles.value)
    deleteOpen.value = false
    pendingDelete.value = null
    if (sessions.value.length === 1 && page.value > 0) page.value -= 1
    await load()
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('sessions.deleteFailed')
  } finally {
    deleting.value = null
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <PageHeader
    :eyebrow="t('sessions.eyebrow')"
    :title="t('sessions.title')"
    :subtitle="t('sessions.subtitle')"
  >
    <template #actions>
      <select
        class="select"
        style="width: auto"
        :value="filter"
        @change="changeFilter(($event.target as HTMLSelectElement).value)"
      >
        <option value="">{{ t('sessions.allStatuses') }}</option>
        <option v-for="status in statusOptions" :key="status" :value="status">
          {{ labels.recordingStatus(status) }}
        </option>
      </select>
      <button class="btn" type="button" :disabled="loading" @click="load">
        {{ t('common.refresh') }}
      </button>
    </template>
  </PageHeader>

  <div v-if="error" class="notice notice-error">{{ error }}</div>

  <div v-if="loading && !sessions.length" class="stack">
    <div v-for="n in 4" :key="n" class="skeleton" />
  </div>

  <EmptyState
    v-else-if="!sessions.length"
    icon="◈"
    :title="t('sessions.empty')"
    :message="filter ? t('sessions.emptyFiltered') : t('sessions.emptyHint')"
  >
    <template #action>
      <button class="btn mt-4" type="button" @click="router.push('/settings')">
        {{ t('sessions.configureLog') }}
      </button>
    </template>
  </EmptyState>

  <template v-else>
    <div class="table-wrap" :style="{ opacity: loading ? 0.55 : 1 }">
      <table class="table">
        <thead>
          <tr>
            <th>{{ t('common.started') }}</th>
            <th>{{ t('common.hero') }}</th>
            <th>{{ t('common.source') }}</th>
            <th>{{ t('common.recording') }}</th>
            <th>{{ t('sessions.tableAnalysis') }}</th>
            <th>{{ t('sessions.tableStopReason') }}</th>
            <th class="num">{{ t('common.confidence') }}</th>
            <th style="width: 84px"></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="session in sessions" :key="session.id" @click="openSession(session)">
            <td>
              <div>{{ formatDateTime(session.started_at) }}</div>
              <div class="faint mono">{{ session.id }}</div>
            </td>
            <td>{{ session.hero_name ?? session.hero_id ?? '—' }}</td>
            <td>
              <StatusPill
                :label="labels.source(session.source)"
                :tone="sourceTone(session.source)"
                :dot="false"
              />
            </td>
            <td>
              <StatusPill
                :label="labels.recordingStatus(session.recording_status)"
                :tone="recordingTone(session.recording_status)"
              />
            </td>
            <td class="muted">{{ labels.analysisStatus(session.analysis_status) }}</td>
            <td class="muted">
              {{ session.stop_reason ? labels.stopReason(session.stop_reason) : '—' }}
            </td>
            <td class="num">{{ formatPercent(session.confidence * 100) }}</td>
            <td>
              <button
                class="btn btn-sm btn-danger"
                type="button"
                :disabled="deleting === session.id"
                @click.stop="askDelete(session)"
              >
                {{ t('common.delete') }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="row" style="justify-content: space-between">
      <div class="row">
        <span class="faint">{{ rangeLabel }}</span>
        <label for="sessions-page-size" class="faint" style="font-size: 12px">
          {{ t('sessions.perPage') }}
        </label>
        <select
          id="sessions-page-size"
          class="select"
          style="width: auto"
          :value="pageSize"
          @change="changePageSize(($event.target as HTMLSelectElement).value)"
        >
          <option v-for="size in PAGE_SIZES" :key="size" :value="size">{{ size }}</option>
        </select>
      </div>
      <div class="row">
        <button class="btn btn-sm" type="button" :disabled="page === 0" @click="changePage(-1)">
          {{ t('common.previous') }}
        </button>
        <span class="muted">{{ t('common.page', { page: page + 1, pages: pageCount }) }}</span>
        <button
          class="btn btn-sm"
          type="button"
          :disabled="page >= pageCount - 1"
          @click="changePage(1)"
        >
          {{ t('common.next') }}
        </button>
      </div>
    </div>
  </template>

  <ConfirmDialog
    :open="deleteOpen"
    :title="t('sessions.deleteTitle')"
    :message="t('sessions.deleteMessage')"
    :cancel-label="t('common.cancel')"
    :confirm-label="deleting ? t('sessions.deleting') : t('common.delete')"
    :busy="Boolean(deleting)"
    @cancel="cancelDelete"
    @confirm="confirmDelete"
  >
    <label v-if="pendingDelete?.recording_status === 'COMPLETED'" class="checkbox checkbox-danger">
      <input v-model="deleteFiles" type="checkbox" :disabled="Boolean(deleting)" />
      <span>
        {{ t('sessions.deleteFiles') }}
        <small>{{ t('sessions.deleteFilesHint') }}</small>
      </span>
    </label>
  </ConfirmDialog>
</template>

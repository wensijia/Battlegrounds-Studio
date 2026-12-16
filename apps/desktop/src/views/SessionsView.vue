<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import EmptyState from '../components/EmptyState.vue'
import PageHeader from '../components/PageHeader.vue'
import StatusPill from '../components/StatusPill.vue'
import { ApiError, sessionApi } from '../api'
import type { SessionSummary } from '../api/types'
import { useLabels } from '../i18n/labels'
import { useAppStore } from '../stores/app'
import { formatDateTime, formatPercent } from '../utils/format'

const router = useRouter()
const { t } = useI18n()
const labels = useLabels()
const store = useAppStore()
const sessions = ref<SessionSummary[]>([])
const total = ref(0)
const loading = ref(true)
const error = ref<string | null>(null)
const notice = ref<string | null>(null)
const filter = ref('')
const PAGE_SIZES = [25, 50, 100]
const PAGE_SIZE_KEY = 'bgs.sessionPageSize'
const pageSize = ref(readPageSize())
const page = ref(0)
const deleting = ref<string | null>(null)
const batchDeleting = ref(false)
const pendingDelete = ref<SessionSummary | null>(null)
const deleteMode = ref<'single' | 'batch' | null>(null)
const deleteFiles = ref(false)
const selectedIds = ref<string[]>([])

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
const selectedIdSet = computed(() => new Set(selectedIds.value))
const selectedCount = computed(() => selectedIds.value.length)
const selectedSessions = computed(() =>
  sessions.value.filter((session) => selectedIdSet.value.has(session.id)),
)
const pageSelectedCount = computed(() => selectedSessions.value.length)
const allPageSelected = computed(
  () => sessions.value.length > 0 && pageSelectedCount.value === sessions.value.length,
)
const somePageSelected = computed(
  () => pageSelectedCount.value > 0 && !allPageSelected.value,
)
const deleteOpen = computed(() => deleteMode.value !== null)
const deleteBusy = computed(() => deleting.value !== null || batchDeleting.value)
const deleteTitle = computed(() =>
  deleteMode.value === 'batch'
    ? t('sessions.batchDeleteTitle', { count: selectedCount.value })
    : t('sessions.deleteTitle'),
)
const deleteMessage = computed(() =>
  deleteMode.value === 'batch'
    ? t('sessions.batchDeleteMessage')
    : t('sessions.deleteMessage'),
)
const canDeleteFiles = computed(() =>
  deleteMode.value === 'batch'
    ? selectedSessions.value.some((session) => session.recording_status === 'COMPLETED')
    : pendingDelete.value?.recording_status === 'COMPLETED',
)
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
  notice.value = null
  selectedIds.value = []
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

function toggleSelected(id: string): void {
  if (loading.value || deleteBusy.value) return
  selectedIds.value = selectedIdSet.value.has(id)
    ? selectedIds.value.filter((selectedId) => selectedId !== id)
    : [...selectedIds.value, id]
}

function togglePageSelection(): void {
  if (loading.value || deleteBusy.value) return
  if (allPageSelected.value) {
    const pageIds = new Set(sessions.value.map((session) => session.id))
    selectedIds.value = selectedIds.value.filter((id) => !pageIds.has(id))
    return
  }
  const next = new Set(selectedIds.value)
  for (const session of sessions.value) next.add(session.id)
  selectedIds.value = [...next]
}

function clearSelection(): void {
  selectedIds.value = []
}

function askDelete(session: SessionSummary): void {
  pendingDelete.value = session
  deleteMode.value = 'single'
  deleteFiles.value = false
}

function askBatchDelete(): void {
  if (!selectedCount.value || loading.value) return
  pendingDelete.value = null
  deleteMode.value = 'batch'
  deleteFiles.value = false
}

function closeDeleteDialog(): void {
  deleteMode.value = null
  pendingDelete.value = null
  deleteFiles.value = false
}

function cancelDelete(): void {
  if (deleteBusy.value) return
  closeDeleteDialog()
}

async function confirmDelete(): Promise<void> {
  notice.value = null
  if (deleteMode.value === 'batch') {
    const ids = [...selectedIds.value]
    if (!ids.length) {
      closeDeleteDialog()
      return
    }
    batchDeleting.value = true
    error.value = null
    try {
      const result = await sessionApi.removeMany(ids, deleteFiles.value)
      closeDeleteDialog()
      const remaining = Math.max(0, total.value - result.deleted)
      const lastPage = Math.max(0, Math.ceil(remaining / pageSize.value) - 1)
      if (page.value > lastPage) page.value = lastPage
      await load()
      const warnings: string[] = []
      if (result.missing_ids.length) {
        warnings.push(t('sessions.batchDeleteMissing', { count: result.missing_ids.length }))
      }
      if (result.file_errors.length) {
        warnings.push(
          t('sessions.fileDeleteFailed', { errors: result.file_errors.join('; ') }),
        )
      }
      if (warnings.length) notice.value = warnings.join(' ')
    } catch (err) {
      error.value = err instanceof ApiError ? err.message : t('sessions.deleteFailed')
    } finally {
      batchDeleting.value = false
    }
    return
  }
  const session = pendingDelete.value
  if (!session) return
  deleting.value = session.id
  error.value = null
  try {
    const result = await sessionApi.remove(session.id, deleteFiles.value)
    closeDeleteDialog()
    if (sessions.value.length === 1 && page.value > 0) page.value -= 1
    await load()
    if (result.file_errors.length) {
      notice.value = t('sessions.fileDeleteFailed', {
        errors: result.file_errors.join('; '),
      })
    }
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('sessions.deleteFailed')
  } finally {
    deleting.value = null
  }
}

onMounted(() => {
  void load()
})

// The agent publishes session.ended after the recording and rank have been
// finalized. Reload the current page and filter so a newly finished match
// appears without a manual browser refresh.
watch(
  () => store.lastEvent,
  (event) => {
    if (event?.type === 'session.ended') void load()
  },
)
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
  <div v-if="notice" class="notice notice-warn">{{ notice }}</div>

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
    <div v-if="selectedCount" class="selection-bar">
      <span class="muted">{{ t('sessions.selectedCount', { count: selectedCount }) }}</span>
      <div class="row">
        <button class="btn btn-sm btn-ghost" type="button" @click="clearSelection">
          {{ t('sessions.clearSelection') }}
        </button>
        <button
          class="btn btn-sm btn-danger"
          type="button"
          data-testid="batch-delete"
          :disabled="loading || deleteBusy"
          @click="askBatchDelete"
        >
          {{ t('sessions.deleteSelected') }}
        </button>
      </div>
    </div>

    <div class="table-wrap" :style="{ opacity: loading ? 0.55 : 1 }">
      <table class="table">
        <thead>
          <tr>
            <th class="col-select">
              <input
                type="checkbox"
                :checked="allPageSelected"
                :indeterminate="somePageSelected"
                :disabled="loading || deleteBusy"
                :aria-label="t('sessions.selectAll')"
                :title="t('sessions.selectAll')"
                @change="togglePageSelection"
              />
            </th>
            <th>{{ t('common.started') }}</th>
            <th>{{ t('common.hero') }}</th>
            <th class="num">{{ t('sessions.rank') }}</th>
            <th>{{ t('common.source') }}</th>
            <th>{{ t('common.recording') }}</th>
            <th>{{ t('sessions.tableAnalysis') }}</th>
            <th>{{ t('sessions.tableStopReason') }}</th>
            <th class="num" :title="t('sessions.confidenceHint')">
              {{ t('common.confidence') }}
              <span aria-hidden="true">ⓘ</span>
            </th>
            <th style="width: 84px"></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="session in sessions" :key="session.id" @click="openSession(session)">
            <td class="col-select" @click.stop>
              <input
                type="checkbox"
                :checked="selectedIdSet.has(session.id)"
                :disabled="loading || deleteBusy"
                :aria-label="t('sessions.selectSession', { id: session.id })"
                @change="toggleSelected(session.id)"
              />
            </td>
            <td>
              <div>{{ formatDateTime(session.started_at) }}</div>
              <div class="faint mono">{{ session.id }}</div>
            </td>
            <td>{{ session.hero_name ?? session.hero_id ?? '—' }}</td>
            <td class="num">
              <strong v-if="session.result_rank">
                {{ t('sessions.rankValue', { rank: session.result_rank }) }}
              </strong>
              <span v-else class="faint">{{ t('sessions.rankUnknown') }}</span>
            </td>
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
                :disabled="loading || deleteBusy"
                @click.stop="askDelete(session)"
              >
                {{ t('common.delete') }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <p class="confidence-note faint">{{ t('sessions.confidenceHint') }}</p>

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
    :title="deleteTitle"
    :message="deleteMessage"
    :cancel-label="t('common.cancel')"
    :confirm-label="deleteBusy ? t('sessions.deleting') : t('common.delete')"
    :busy="deleteBusy"
    @cancel="cancelDelete"
    @confirm="confirmDelete"
  >
    <label v-if="canDeleteFiles" class="checkbox checkbox-danger">
      <input v-model="deleteFiles" type="checkbox" :disabled="deleteBusy" />
      <span>
        {{ t('sessions.deleteFiles') }}
        <small>{{ t('sessions.deleteFilesHint') }}</small>
      </span>
    </label>
  </ConfirmDialog>
</template>

<style scoped>
.selection-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  padding: 8px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel-2);
  font-size: 13px;
}

.col-select {
  width: 38px;
  padding-right: 0 !important;
  text-align: center;
}

.col-select input {
  width: 15px;
  height: 15px;
  cursor: pointer;
  accent-color: var(--accent);
}

.confidence-note {
  margin: 8px 2px 14px;
  font-size: 12px;
  line-height: 1.55;
}
</style>

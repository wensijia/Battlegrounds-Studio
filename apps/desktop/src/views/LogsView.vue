<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import PageHeader from '../components/PageHeader.vue'
import StatusPill from '../components/StatusPill.vue'
import { ApiError, logsApi } from '../api'
import type { LogEntry } from '../api/types'
import { formatTime } from '../utils/format'

const { t } = useI18n()
const entries = ref<LogEntry[]>([])
const total = ref(0)
const path = ref('')
const truncated = ref(false)
const loading = ref(true)
const error = ref<string | null>(null)
const level = ref('')
const search = ref('')
const autoRefresh = ref(true)
let timer: ReturnType<typeof setInterval> | null = null

const levelOptions = ['INFO', 'WARNING', 'ERROR']
const isEmpty = computed(() => !loading.value && entries.value.length === 0)

function levelTone(value: string): 'ok' | 'warn' | 'bad' | 'neutral' | 'info' {
  if (value === 'error' || value === 'critical') return 'bad'
  if (value === 'warning') return 'warn'
  if (value === 'debug') return 'neutral'
  return 'info'
}

async function load(quiet = false): Promise<void> {
  if (!quiet) loading.value = true
  error.value = null
  try {
    const payload = await logsApi.list({
      limit: 400,
      level: level.value || undefined,
      q: search.value.trim() || undefined,
    })
    entries.value = payload.entries
    total.value = payload.total
    path.value = payload.path
    truncated.value = payload.truncated
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('logs.loadFailed')
  } finally {
    loading.value = false
  }
}

function schedule(): void {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
  if (autoRefresh.value) {
    timer = setInterval(() => {
      void load(true)
    }, 4000)
  }
}

watch(autoRefresh, schedule)
watch([level, search], () => void load())

onMounted(() => {
  void load()
  schedule()
})
onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})
</script>

<template>
  <PageHeader :eyebrow="t('logs.eyebrow')" :title="t('logs.title')" :subtitle="t('logs.subtitle')">
    <template #actions>
      <select v-model="level" class="select" style="width: auto">
        <option value="">{{ t('logs.allLevels') }}</option>
        <option v-for="option in levelOptions" :key="option" :value="option">
          {{ option }}
        </option>
      </select>
      <input
        v-model="search"
        class="input"
        style="width: 220px"
        :placeholder="t('logs.searchPlaceholder')"
      />
      <label class="row faint" style="gap: 6px">
        <input v-model="autoRefresh" type="checkbox" />
        {{ t('logs.autoRefresh') }}
      </label>
      <button class="btn" type="button" :disabled="loading" @click="load()">
        {{ t('common.refresh') }}
      </button>
    </template>
  </PageHeader>

  <div v-if="error" class="notice notice-error">{{ error }}</div>

  <div class="card" style="margin-bottom: 18px">
    <div class="row" style="justify-content: space-between; gap: 16px">
      <div>
        <div class="faint">{{ t('logs.file') }}</div>
        <div class="mono" style="overflow-wrap: anywhere">{{ path || '—' }}</div>
      </div>
      <div class="muted" style="text-align: right">
        {{ t('logs.showing', { count: entries.length, total }) }}
        <div v-if="truncated" class="faint">{{ t('logs.truncated') }}</div>
      </div>
    </div>
  </div>

  <div v-if="loading" class="stack">
    <div v-for="n in 6" :key="n" class="skeleton" style="height: 34px" />
  </div>

  <div v-else-if="isEmpty" class="empty">
    <div class="empty-icon">≡</div>
    <h2>{{ t('logs.empty') }}</h2>
    <p>{{ t('logs.emptyHint') }}</p>
  </div>

  <div v-else class="table-wrap">
    <table class="table">
      <thead>
        <tr>
          <th style="width: 92px">{{ t('logs.time') }}</th>
          <th style="width: 84px">{{ t('logs.level') }}</th>
          <th style="width: 230px">{{ t('logs.event') }}</th>
          <th style="width: 150px">{{ t('logs.logger') }}</th>
          <th>{{ t('logs.detail') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(entry, index) in entries" :key="`${entry.raw}-${index}`">
          <td class="mono faint">{{ entry.time ? formatTime(entry.time) : '—' }}</td>
          <td>
            <StatusPill
              :label="entry.level.toUpperCase()"
              :tone="levelTone(entry.level)"
              :dot="false"
            />
          </td>
          <td class="mono" :title="entry.raw">{{ entry.event }}</td>
          <td class="muted mono" style="overflow-wrap: anywhere">{{ entry.logger || '—' }}</td>
          <td class="muted mono" style="overflow-wrap: anywhere" :title="entry.raw">{{ entry.detail || '—' }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

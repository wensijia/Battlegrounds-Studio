<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { storeToRefs } from 'pinia'
import EmptyState from '../components/EmptyState.vue'
import PageHeader from '../components/PageHeader.vue'
import StatCard from '../components/StatCard.vue'
import StatusPill from '../components/StatusPill.vue'
import { useAppStore } from '../stores/app'
import type { DashboardWarning, SessionSummary } from '../api/types'
import { useLabels } from '../i18n/labels'
import {
  formatBytes,
  formatDateTime,
  formatDuration,
  formatPercent,
  relativeTime,
} from '../utils/format'

const store = useAppStore()
const router = useRouter()
const { t, te } = useI18n()
const labels = useLabels()
const { dashboard, loading, actionPending } = storeToRefs(store)

const stats = computed(() => dashboard.value?.stats)
const agent = computed(() => dashboard.value?.agent)
const disk = computed(() => dashboard.value?.disk)

const diskUsedLabel = computed(() =>
  disk.value
    ? t('dashboard.usedOf', {
        used: formatBytes(disk.value.used_bytes),
        total: formatBytes(disk.value.total_bytes),
      })
    : '—',
)

const logTone = computed<'ok' | 'warn' | 'bad' | 'neutral'>(() => {
  const status = agent.value?.log_source.status
  if (status === 'OK') return 'ok'
  if (status === 'READ_ERROR' || status === 'ROTATED') return 'warn'
  if (status === 'MISSING') return 'bad'
  return 'neutral'
})

const agentStateLabel = computed(() => {
  const state = agent.value?.state
  if (!state) return t('common.unknown')
  const key = `agentState.${state}`
  return te(key) ? t(key) : state.replace(/_/g, ' ').toLowerCase()
})

function recordingTone(status: string): 'ok' | 'warn' | 'bad' | 'neutral' | 'info' {
  if (status === 'COMPLETED') return 'ok'
  if (status === 'RECORDING' || status === 'STARTING') return 'warn'
  if (status === 'FAILED') return 'bad'
  if (status === 'UNAVAILABLE') return 'neutral'
  return 'info'
}

function warningText(warning: DashboardWarning): string {
  const key = `warnings.${warning.code}`
  return te(key) ? t(key) : warning.message
}

function openSession(session: SessionSummary): void {
  void router.push({ name: 'session-detail', params: { id: session.id } })
}

function openSettings(): void {
  void router.push({ name: 'settings' })
}
</script>

<template>
  <PageHeader
    :eyebrow="t('dashboard.eyebrow')"
    :title="t('dashboard.title')"
    :subtitle="
      dashboard?.profile
        ? t('dashboard.subtitle', { name: dashboard.profile.display_name })
        : t('dashboard.noProfile')
    "
  >
    <template #actions>
      <button class="btn" type="button" :disabled="!!actionPending" @click="store.rescanLogs()">
        {{ t('dashboard.rescan') }}
      </button>
      <button class="btn btn-primary" type="button" @click="openSettings">
        {{ t('dashboard.openSettings') }}
      </button>
    </template>
  </PageHeader>

  <div v-if="loading && !dashboard" class="stat-grid">
    <div v-for="n in 4" :key="n" class="skeleton" />
  </div>

  <template v-else-if="dashboard">
    <div v-if="dashboard.warnings.length" class="notice notice-warn">
      <div>
        <strong>{{ t('dashboard.attention') }}</strong>
        <ul class="mt-2" style="margin: 8px 0 0; padding-left: 18px">
          <li v-for="warning in dashboard.warnings" :key="warning.code">
            {{ warningText(warning) }}
          </li>
        </ul>
      </div>
    </div>

    <section class="stat-grid">
      <StatCard
        :label="t('dashboard.sessions')"
        :value="stats?.sessions_total ?? 0"
        :hint="t('dashboard.capturedToday', { count: stats?.sessions_today ?? 0 })"
      />
      <StatCard
        :label="t('dashboard.recordings')"
        :value="stats?.recordings_total ?? 0"
        :hint="t('dashboard.finishedToday', { count: stats?.recordings_today ?? 0 })"
      />
      <StatCard
        :label="t('dashboard.storageUsed')"
        :value="formatBytes(stats?.storage_bytes ?? 0)"
        :hint="diskUsedLabel"
      />
      <StatCard
        :label="t('dashboard.lastSession')"
        :value="stats?.last_session_at ? relativeTime(stats.last_session_at) : '—'"
        :hint="
          stats?.last_session_at
            ? formatDateTime(stats.last_session_at)
            : t('dashboard.noGames')
        "
      />
    </section>

    <div class="split">
      <section class="card">
        <div class="card-head">
          <h2>{{ t('dashboard.agent') }}</h2>
          <span class="spacer" />
          <StatusPill
            :label="agentStateLabel"
            :tone="agent?.state === 'ERROR' ? 'bad' : agent?.running ? 'ok' : 'neutral'"
            :pulse="agent?.state === 'RECORDING'"
          />
        </div>

        <div class="detail-grid">
          <div class="kv">
            <dt>{{ t('dashboard.process') }}</dt>
            <dd>
              <StatusPill
                :label="agent?.game_process_detected ? t('dashboard.detected') : t('dashboard.notRunning')"
                :tone="agent?.game_process_detected ? 'ok' : 'neutral'"
              />
            </dd>
          </div>
          <div class="kv">
            <dt>{{ t('dashboard.obs') }}</dt>
            <dd>
              <StatusPill
                :label="
                  agent?.obs.connected
                    ? agent.obs.mock
                      ? t('dashboard.connectedMock', { mode: labels.obsMode(agent.obs.mode) })
                      : t('dashboard.connected')
                    : t('dashboard.disconnected')
                "
                :tone="agent?.obs.connected ? 'ok' : 'bad'"
              />
            </dd>
          </div>
          <div class="kv">
            <dt>Power.log</dt>
            <dd>
              <StatusPill
                :label="labels.logStatus(agent?.log_source.status)"
                :tone="logTone"
              />
            </dd>
          </div>
          <div class="kv">
            <dt>{{ t('dashboard.activeSession') }}</dt>
            <dd class="mono">{{ agent?.active_session_id ?? '—' }}</dd>
          </div>
        </div>

        <div class="mt-4">
          <div class="stat-label" style="margin-bottom: 4px">{{ t('dashboard.logSource') }}</div>
          <div class="mono muted" style="word-break: break-all">
            {{ agent?.log_source.path ?? t('dashboard.notConfigured') }}
          </div>
          <div v-if="agent?.log_source.detail" class="faint mt-2">
            {{ agent.log_source.detail }}
          </div>
        </div>

        <div v-if="agent?.last_error" class="notice notice-error mt-4">
          {{ agent.last_error }}
        </div>

        <div class="row mt-4">
          <button
            v-if="!agent?.running"
            class="btn btn-primary"
            type="button"
            :disabled="!!actionPending"
            @click="store.startAgent()"
          >
            {{ t('dashboard.startAgent') }}
          </button>
          <button
            v-else
            class="btn"
            type="button"
            :disabled="!!actionPending"
            @click="store.stopAgent()"
          >
            {{ t('dashboard.stopAgent') }}
          </button>
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <h3>{{ t('dashboard.storage') }}</h3>
          <span class="spacer" />
          <span class="faint">{{ formatPercent(disk?.percent_used) }}</span>
        </div>
        <div class="bar"><span :style="{ width: `${Math.min(disk?.percent_used ?? 0, 100)}%` }" /></div>
        <div class="detail-grid mt-4">
          <div class="kv">
            <dt>{{ t('dashboard.free') }}</dt>
            <dd>{{ formatBytes(disk?.free_bytes) }}</dd>
          </div>
          <div class="kv">
            <dt>{{ t('dashboard.recordings') }}</dt>
            <dd>{{ t('dashboard.fileCount', { count: stats?.recordings_total ?? 0 }) }}</dd>
          </div>
        </div>
        <p class="faint mt-4">{{ t('dashboard.storageNote') }}</p>
      </section>
    </div>

    <section class="card">
      <div class="card-head">
        <h2>{{ t('dashboard.recentSessions') }}</h2>
        <span class="spacer" />
        <button class="btn btn-ghost btn-sm" type="button" @click="router.push('/sessions')">
          {{ t('dashboard.viewAll') }}
        </button>
      </div>

      <EmptyState
        v-if="!dashboard.recent_sessions.length"
        icon="◈"
        :title="t('dashboard.noSessions')"
        :message="t('dashboard.noSessionsHint')"
      />
      <div v-else class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>{{ t('common.started') }}</th>
              <th>{{ t('common.hero') }}</th>
              <th>{{ t('common.source') }}</th>
              <th>{{ t('common.recording') }}</th>
              <th class="num">{{ t('common.confidence') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="session in dashboard.recent_sessions"
              :key="session.id"
              @click="openSession(session)"
            >
              <td>{{ formatDateTime(session.started_at) }}</td>
              <td>{{ session.hero_name ?? session.hero_id ?? '—' }}</td>
              <td>
                <span class="pill pill-neutral">{{ labels.source(session.source) }}</span>
              </td>
              <td>
                <StatusPill
                  :label="labels.recordingStatus(session.recording_status)"
                  :tone="recordingTone(session.recording_status)"
                  :dot="false"
                />
              </td>
              <td class="num">{{ formatPercent(session.confidence * 100) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>{{ t('dashboard.latestRecordings') }}</h2>
        <span class="spacer" />
        <button class="btn btn-ghost btn-sm" type="button" @click="router.push('/recordings')">
          {{ t('dashboard.openLibrary') }}
        </button>
      </div>
      <EmptyState
        v-if="!dashboard.recent_recordings.length"
        icon="▶"
        :title="t('dashboard.noRecordings')"
        :message="t('dashboard.noRecordingsHint')"
      />
      <div v-else class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>{{ t('common.started') }}</th>
              <th class="num">{{ t('common.duration') }}</th>
              <th class="num">{{ t('common.size') }}</th>
              <th>{{ t('common.status') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="recording in dashboard.recent_recordings"
              :key="recording.id"
              @click="router.push('/recordings')"
            >
              <td>{{ formatDateTime(recording.started_at) }}</td>
              <td class="num">{{ formatDuration(recording.duration_ms) }}</td>
              <td class="num">{{ formatBytes(recording.file_size) }}</td>
              <td>
                <StatusPill
                  :label="labels.recordingStatus(recording.status)"
                  :tone="recordingTone(recording.status)"
                />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </template>
</template>

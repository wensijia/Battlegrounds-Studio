<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import PageHeader from '../components/PageHeader.vue'
import StatusPill from '../components/StatusPill.vue'
import { ApiError, agentApi, configApi, systemApi } from '../api'
import type {
  AgentStatus,
  ConfigPayload,
  DirectoriesPayload,
  DirectoryInfo,
  LogDirDiscovery,
  LogDirValidation,
  ObsTestResult,
  RuntimeConfig,
} from '../api/types'
import { useLabels } from '../i18n/labels'
import { formatBytes } from '../utils/format'

const { t, te } = useI18n()
const labels = useLabels()
const config = ref<ConfigPayload | null>(null)
const directories = ref<DirectoriesPayload | null>(null)
const discovery = ref<LogDirDiscovery | null>(null)
const agentStatus = ref<AgentStatus | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const saving = ref(false)
const message = ref<string | null>(null)
const messageIsError = ref(false)
const logPath = ref('')
const validation = ref<LogDirValidation | null>(null)
const validating = ref(false)
const obsTest = ref<ObsTestResult | null>(null)
const testingObs = ref(false)
const obsPassword = ref('')
const savingObsPassword = ref(false)
const obsPasswordMessage = ref<string | null>(null)

const form = reactive<RuntimeConfig>({
  capture_auto_record: true,
  capture_fallback_record: true,
  capture_fallback_seconds: 20,
  capture_poll_seconds: 2,
  capture_post_game_delay_seconds: 3,
  capture_log_dir: null,
  privacy_keep_raw_lines: false,
  ui_theme: 'dark',
})

const selectedCandidate = computed(() => discovery.value?.selected ?? null)
const missingTools = computed(() => agentStatus.value?.tools.missing ?? [])
const missingToolLabels = computed(() =>
  missingTools.value
    .map((name) => (name === 'ffmpeg' ? t('settings.toolFfmpeg') : t('settings.toolFfprobe')))
    .join(' / '),
)

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const [nextConfig, nextDirectories, nextDiscovery, nextStatus] = await Promise.all([
      configApi.get(),
      systemApi.directories(),
      agentApi.logSources(),
      agentApi.status(),
    ])
    config.value = nextConfig
    directories.value = nextDirectories
    discovery.value = nextDiscovery
    agentStatus.value = nextStatus
    Object.assign(form, nextConfig.values)
    logPath.value = nextConfig.values.capture_log_dir ?? ''
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('settings.loadFailed')
  } finally {
    loading.value = false
  }
}

async function save(): Promise<void> {
  saving.value = true
  message.value = null
  try {
    const next = await configApi.update({
      capture_auto_record: form.capture_auto_record,
      capture_fallback_record: form.capture_fallback_record,
      capture_fallback_seconds: Number(form.capture_fallback_seconds),
      capture_poll_seconds: Number(form.capture_poll_seconds),
      capture_post_game_delay_seconds: Number(form.capture_post_game_delay_seconds),
      capture_log_dir: form.capture_log_dir?.trim() || null,
      privacy_keep_raw_lines: form.privacy_keep_raw_lines,
      ui_theme: form.ui_theme,
    })
    config.value = next
    Object.assign(form, next.values)
    message.value = t('settings.saved')
    messageIsError.value = false
  } catch (err) {
    message.value = err instanceof ApiError ? err.message : t('settings.saveFailed')
    messageIsError.value = true
  } finally {
    saving.value = false
  }
}

function useCandidate(path: string): void {
  form.capture_log_dir = path
  logPath.value = path
  validation.value = null
}

async function rediscover(): Promise<void> {
  await agentApi.rescan()
  await load()
}

async function validateLogDir(): Promise<void> {
  if (!logPath.value.trim()) return
  validating.value = true
  validation.value = null
  try {
    validation.value = await agentApi.validateLogSource(logPath.value.trim())
    form.capture_log_dir = validation.value.path
  } catch (err) {
    validation.value = {
      path: logPath.value,
      exists: false,
      has_power_log: false,
      message: err instanceof ApiError ? err.message : t('settings.validationFailed'),
    }
  } finally {
    validating.value = false
  }
}

async function testObs(): Promise<void> {
  testingObs.value = true
  obsTest.value = null
  try {
    obsTest.value = await agentApi.testObs()
  } catch (err) {
    obsTest.value = {
      connected: false,
      server_version: null,
      error: err instanceof ApiError ? err.message : t('settings.notReachable'),
      mode: config.value?.obs_mode ?? 'unknown',
    }
  } finally {
    testingObs.value = false
  }
}

async function saveObsPassword(): Promise<void> {
  savingObsPassword.value = true
  obsPasswordMessage.value = null
  try {
    const result = await agentApi.setObsPassword(obsPassword.value)
    obsPassword.value = ''
    obsPasswordMessage.value = result.stored
      ? t('settings.passwordStored', { name: result.secret_name })
      : t('settings.passwordCleared')
  } catch (err) {
    obsPasswordMessage.value = err instanceof ApiError ? err.message : t('settings.passwordFailed')
  } finally {
    savingObsPassword.value = false
  }
}

function directoryLabel(directory: DirectoryInfo): string {
  const key = `settings.dirs.${directory.key}`
  return te(key) ? t(key) : directory.label
}

function sourceLabel(source: string): string {
  if (source.startsWith('registry')) return t('settings.sources.registry')
  const map: Record<string, string> = {
    'running game process': t('settings.sources.process'),
    'running game process (session folder)': t('settings.sources.processSession'),
    'steam library': t('settings.sources.steam'),
    'manual override': t('settings.sources.manual'),
    'drive scan': t('settings.sources.drive'),
    environment: t('settings.sources.environment'),
    'blizzard local appdata': t('settings.sources.blizzard'),
    'blizzard programdata': t('settings.sources.programdata'),
    'PROGRAMFILES default': t('settings.sources.programfiles'),
    'PROGRAMFILES(X86) default': t('settings.sources.programfiles'),
  }
  return map[source] ?? source
}

onMounted(() => {
  void load()
})
</script>

<template>
  <PageHeader
    :eyebrow="t('settings.eyebrow')"
    :title="t('settings.title')"
    :subtitle="t('settings.subtitle')"
  >
    <template #actions>
      <button class="btn" type="button" :disabled="loading" @click="load">
        {{ t('settings.reload') }}
      </button>
      <button class="btn btn-primary" type="button" :disabled="saving || loading" @click="save">
        <span v-if="saving" class="spinner" />
        {{ t('settings.save') }}
      </button>
    </template>
  </PageHeader>

  <div v-if="error" class="notice notice-error">{{ error }}</div>
  <div v-if="message" class="notice" :class="{ 'notice-warn': messageIsError }">
    {{ message }}
  </div>

  <div v-if="loading" class="stack">
    <div class="skeleton" style="height: 220px" />
    <div class="skeleton" style="height: 220px" />
  </div>

  <template v-else-if="config">
    <div class="split">
      <section class="card">
        <div class="card-head">
          <h2>{{ t('settings.capture') }}</h2>
          <span class="spacer" />
          <StatusPill :label="config.environment" tone="info" :dot="false" />
        </div>

        <div class="stack" style="gap: 16px">
          <label class="checkbox">
            <input v-model="form.capture_auto_record" type="checkbox" />
            <span>
              {{ t('settings.autoRecord') }}
              <small>{{ t('settings.autoRecordHint') }}</small>
            </span>
          </label>

          <label class="checkbox">
            <input v-model="form.capture_fallback_record" type="checkbox" />
            <span>
              {{ t('settings.fallback') }}
              <small>{{ t('settings.fallbackHint') }}</small>
            </span>
          </label>

          <label class="checkbox">
            <input v-model="form.privacy_keep_raw_lines" type="checkbox" />
            <span>
              {{ t('settings.keepRaw') }}
              <small>{{ t('settings.keepRawHint') }}</small>
            </span>
          </label>

          <div class="form-grid">
            <div class="field">
              <label for="fallback-seconds">{{ t('settings.fallbackDelay') }}</label>
              <input
                id="fallback-seconds"
                v-model.number="form.capture_fallback_seconds"
                class="input"
                type="number"
                min="0"
                max="600"
                step="1"
              />
            </div>
            <div class="field">
              <label for="poll-seconds">{{ t('settings.pollInterval') }}</label>
              <input
                id="poll-seconds"
                v-model.number="form.capture_poll_seconds"
                class="input"
                type="number"
                min="0.5"
                max="60"
                step="0.5"
              />
            </div>
            <div class="field">
              <label for="post-game-delay">{{ t('settings.postGameDelay') }}</label>
              <input
                id="post-game-delay"
                v-model.number="form.capture_post_game_delay_seconds"
                class="input"
                type="number"
                min="0.5"
                max="30"
                step="0.5"
              />
              <p class="hint">{{ t('settings.postGameDelayHint') }}</p>
            </div>
            <div class="field">
              <label for="theme">{{ t('settings.theme') }}</label>
              <select id="theme" v-model="form.ui_theme" class="select">
                <option value="dark">{{ labels.theme('dark') }}</option>
                <option value="light">{{ labels.theme('light') }}</option>
                <option value="system">{{ labels.theme('system') }}</option>
              </select>
            </div>
          </div>
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <h2>{{ t('settings.obs') }}</h2>
          <span class="spacer" />
          <StatusPill
            :label="labels.obsMode(config.obs_mode)"
            :tone="config.obs_mode === 'mock' ? 'warn' : 'neutral'"
            :dot="false"
          />
        </div>

        <p class="muted">{{ t('settings.obsIntro') }}</p>

        <div v-if="config.obs_mode === 'mock'" class="notice notice-warn mt-4">
          {{ t('settings.mockNotice') }}
        </div>

        <div class="field mt-4">
          <label for="obs-password">{{ t('settings.password') }}</label>
          <input
            id="obs-password"
            v-model="obsPassword"
            class="input"
            type="password"
            autocomplete="new-password"
            :placeholder="t('settings.passwordPlaceholder')"
            @keyup.enter="saveObsPassword"
          />
          <div class="row">
            <button
              class="btn"
              type="button"
              :disabled="savingObsPassword"
              @click="saveObsPassword"
            >
              <span v-if="savingObsPassword" class="spinner" />
              {{ t('settings.savePassword') }}
            </button>
            <small class="muted">{{ t('settings.passwordHint') }}</small>
          </div>
          <small class="muted">{{ t('settings.passwordNote') }}</small>
          <div v-if="obsPasswordMessage" class="notice notice-warn">
            {{ obsPasswordMessage }}
          </div>
        </div>

        <div class="row mt-4">
          <button class="btn" type="button" :disabled="testingObs" @click="testObs">
            <span v-if="testingObs" class="spinner" />
            {{ t('settings.test') }}
          </button>
        </div>

        <div
          v-if="obsTest"
          class="notice mt-4"
          :class="obsTest.connected ? 'notice-warn' : 'notice-error'"
        >
          <span v-if="obsTest.connected">
            {{
              t('settings.connected', {
                version: obsTest.server_version ?? '',
                mode: labels.obsMode(obsTest.mode),
              })
            }}
          </span>
          <span v-else>{{ obsTest.error ?? t('settings.notReachable') }}</span>
        </div>

        <div class="detail-grid mt-4">
          <div class="kv"><dt>{{ t('settings.mode') }}</dt><dd>{{ labels.obsMode(config.obs_mode) }}</dd></div>
          <div class="kv">
            <dt>{{ t('settings.agent') }}</dt>
            <dd>{{ config.agent_enabled ? t('settings.enabled') : t('settings.disabled') }}</dd>
          </div>
          <div class="kv">
            <dt>{{ t('settings.dataRoot') }}</dt>
            <dd class="mono">{{ config.data_root }}</dd>
          </div>
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <h2>{{ t('settings.tools') }}</h2>
          <span class="spacer" />
          <StatusPill
            :label="missingTools.length ? t('settings.toolMissing') : t('settings.ready')"
            :tone="missingTools.length ? 'warn' : 'ok'"
            :dot="false"
          />
        </div>

        <p class="muted">{{ t('settings.toolsIntro') }}</p>

        <div v-if="missingTools.length" class="notice notice-error mt-4">
          {{ t('settings.toolsMissing', { tools: missingToolLabels }) }}
        </div>

        <div class="detail-grid mt-4">
          <div class="kv">
            <dt>{{ t('settings.toolFfmpeg') }}</dt>
            <dd class="mono">{{ agentStatus?.tools.ffmpeg ?? t('settings.toolPathMissing') }}</dd>
          </div>
          <div class="kv">
            <dt>{{ t('settings.toolFfprobe') }}</dt>
            <dd class="mono">{{ agentStatus?.tools.ffprobe ?? t('settings.toolPathMissing') }}</dd>
          </div>
        </div>
      </section>
    </div>

    <section class="card">
      <div class="card-head">
        <h2>{{ t('settings.logSource') }}</h2>
        <span class="spacer" />
        <button
          class="btn btn-sm"
          type="button"
          @click="rediscover"
        >
          {{ t('dashboard.rescan') }}
        </button>
      </div>

      <p class="muted">{{ t('settings.logIntro') }}</p>

      <div class="row mt-4">
        <input
          v-model="logPath"
          class="input"
          style="flex: 1; min-width: 260px"
          placeholder="D:\Games\Hearthstone\Logs\Hearthstone_YYYY_MM_DD_HH_MM_SS"
          :aria-label="t('settings.logSource')"
        />
        <button class="btn" type="button" :disabled="validating" @click="validateLogDir">
          <span v-if="validating" class="spinner" />
          {{ t('settings.validate') }}
        </button>
        <button class="btn btn-ghost" type="button" @click="useCandidate(logPath)">
          {{ t('settings.usePath') }}
        </button>
      </div>

      <div
        v-if="validation"
        class="notice mt-4"
        :class="validation.has_power_log ? 'notice-warn' : ''"
      >
        <strong>
          {{ validation.has_power_log ? t('settings.powerFound') : t('settings.checkFolder') }}
        </strong>
        <span>
          {{
            validation.has_power_log
              ? t('settings.powerFoundHint')
              : t('settings.powerMissingHint')
          }}
        </span>
      </div>

      <div class="faint mt-4" style="margin-bottom: 8px">
        {{ t('settings.discovered') }}
        <span v-if="selectedCandidate" class="mono">
          · {{ t('settings.selected', { path: selectedCandidate }) }}
        </span>
      </div>

      <div v-if="discovery?.candidates.length" class="candidate-list">
        <div
          v-for="candidate in discovery.candidates"
          :key="candidate.path"
          class="candidate"
          :class="{ selected: candidate.path === selectedCandidate }"
        >
          <StatusPill
            :label="
              candidate.has_power_log
                ? 'Power.log'
                : candidate.exists
                  ? t('settings.noPowerLog')
                  : t('settings.missing')
            "
            :tone="candidate.has_power_log ? 'ok' : candidate.exists ? 'warn' : 'bad'"
            :dot="false"
          />
          <div class="path" :title="candidate.path">{{ candidate.path }}</div>
          <span class="faint" style="white-space: nowrap">{{ sourceLabel(candidate.source) }}</span>
          <button class="btn btn-sm" type="button" @click="useCandidate(candidate.path)">
            {{ t('common.use') }}
          </button>
        </div>
      </div>
      <div v-else class="empty" style="padding: 24px">
        <strong>{{ t('settings.noCandidates') }}</strong>
        <span class="faint">{{ t('settings.noCandidatesHint') }}</span>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>{{ t('settings.storage') }}</h2>
        <span class="spacer" />
        <span class="faint">{{ directories?.data_root }}</span>
      </div>
      <div v-if="directories" class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>{{ t('settings.folder') }}</th>
              <th>{{ t('common.path') }}</th>
              <th class="num">{{ t('settings.files') }}</th>
              <th class="num">{{ t('common.size') }}</th>
              <th>{{ t('common.status') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="directory in directories.directories" :key="directory.key">
              <td>{{ directoryLabel(directory) }}</td>
              <td class="mono faint" style="max-width: 380px; overflow: hidden; text-overflow: ellipsis">
                {{ directory.path }}
              </td>
              <td class="num">{{ directory.file_count }}</td>
              <td class="num">{{ formatBytes(directory.size_bytes) }}</td>
              <td>
                <StatusPill
                  :label="
                    directory.exists
                      ? directory.writable
                        ? t('settings.ready')
                        : t('settings.readOnly')
                      : t('settings.missing')
                  "
                  :tone="directory.exists ? (directory.writable ? 'ok' : 'warn') : 'bad'"
                  :dot="false"
                />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </template>
</template>

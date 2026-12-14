<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { storeToRefs } from 'pinia'
import { useI18n } from 'vue-i18n'
import { RouterLink, RouterView } from 'vue-router'
import StatusPill from './components/StatusPill.vue'
import { setLocale, SUPPORTED_LOCALES, type AppLocale } from './i18n'
import { useAppStore } from './stores/app'

const store = useAppStore()
const { dashboard, connection, toasts, error } = storeToRefs(store)
const { t, te, locale } = useI18n()

const currentLocale = computed<AppLocale>({
  get: () => (locale.value as AppLocale) ?? 'zh-CN',
  set: (value) => setLocale(value),
})

const agentState = computed(() => dashboard.value?.agent.state ?? 'UNKNOWN')
const agentTone = computed<'ok' | 'warn' | 'bad' | 'info' | 'neutral'>(() => {
  switch (agentState.value) {
    case 'RECORDING':
    case 'GAME_DETECTED':
    case 'WAITING_FOR_GAME':
      return 'ok'
    case 'FINALIZING':
    case 'STARTING':
    case 'WAITING_FOR_PROFILE':
      return 'warn'
    case 'ERROR':
      return 'bad'
    case 'STOPPED':
      return 'neutral'
    default:
      return 'info'
  }
})

const agentLabel = computed(() => {
  if (!dashboard.value) return t('common.connecting')
  if (!dashboard.value.agent.running) return t('agentState.STOPPED')
  const key = `agentState.${agentState.value}`
  return te(key) ? t(key) : agentState.value.replace(/_/g, ' ').toLowerCase()
})

const connectionLabel = computed(() =>
  connection.value === 'online'
    ? t('connection.live')
    : connection.value === 'connecting'
      ? t('connection.connecting')
      : t('connection.offline'),
)
const connectionTone = computed<'ok' | 'warn' | 'bad'>(() =>
  connection.value === 'online' ? 'ok' : connection.value === 'connecting' ? 'warn' : 'bad',
)

const initials = computed(() => {
  const name = dashboard.value?.profile?.display_name ?? '?'
  return name
    .split(/\s+/)
    .map((part) => part.charAt(0))
    .slice(0, 2)
    .join('')
    .toUpperCase()
})

onMounted(() => {
  void store.bootstrap()
})
</script>

<template>
  <div class="shell">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-mark">B</div>
        <div>
          <div class="brand-name">Battlegrounds<br />Studio</div>
          <div class="brand-sub">{{ t('app.brandSub') }}</div>
        </div>
      </div>

      <div class="nav-label">{{ t('nav.workspace') }}</div>
      <RouterLink class="nav-link" to="/">
        <span class="nav-icon">▦</span><span>{{ t('nav.dashboard') }}</span>
      </RouterLink>
      <RouterLink class="nav-link" to="/sessions">
        <span class="nav-icon">◈</span><span>{{ t('nav.sessions') }}</span>
      </RouterLink>
      <RouterLink class="nav-link" to="/videos">
        <span class="nav-icon">▣</span><span>{{ t('nav.videos') }}</span>
      </RouterLink>
      <RouterLink class="nav-link" to="/templates">
        <span class="nav-icon">✂</span><span>{{ t('nav.templates') }}</span>
      </RouterLink>
      <RouterLink class="nav-link" to="/recordings">
        <span class="nav-icon">▶</span><span>{{ t('nav.recordings') }}</span>
      </RouterLink>

      <div class="nav-label">{{ t('nav.setup') }}</div>
      <RouterLink class="nav-link" to="/profiles">
        <span class="nav-icon">◉</span><span>{{ t('nav.profiles') }}</span>
      </RouterLink>
      <RouterLink class="nav-link" to="/settings">
        <span class="nav-icon">⚙</span><span>{{ t('nav.settings') }}</span>
      </RouterLink>
      <RouterLink class="nav-link" to="/logs">
        <span class="nav-icon">≡</span><span>{{ t('nav.logs') }}</span>
      </RouterLink>

      <div class="sidebar-footer">
        <div>{{ t('app.version') }}</div>
        <div class="mt-2 faint">{{ t('app.disclaimer') }}</div>
      </div>
    </aside>

    <div class="main">
      <header class="topbar">
        <div class="topbar-title">Battlegrounds Studio</div>
        <div class="topbar-spacer" />
        <label class="lang-switch" :title="t('app.language')">
          <span aria-hidden="true">文</span>
          <select v-model="currentLocale" class="select" :aria-label="t('app.language')">
            <option v-for="item in SUPPORTED_LOCALES" :key="item.value" :value="item.value">
              {{ item.label }}
            </option>
          </select>
        </label>
        <StatusPill
          :label="agentLabel"
          :tone="agentTone"
          :pulse="agentState === 'RECORDING'"
        />
        <StatusPill :label="connectionLabel" :tone="connectionTone" :dot="true" />
        <div v-if="dashboard?.profile" class="topbar-profile">
          <span class="avatar">{{ initials }}</span>
          <span>{{ dashboard.profile.display_name }}</span>
        </div>
      </header>

      <main class="page">
        <div v-if="error" class="notice notice-error">
          <strong>{{ t('app.apiError') }}</strong>
          <span>{{ error }}</span>
        </div>

        <RouterView />

        <div class="toasts">
          <div v-for="toast in toasts" :key="toast.id" class="toast" :class="`toast-${toast.tone}`">
            <span>{{ toast.message }}</span>
            <button
              type="button"
              :aria-label="t('app.dismiss')"
              @click="store.dismissToast(toast.id)"
            >
              ×
            </button>
          </div>
        </div>
      </main>
    </div>
  </div>
</template>

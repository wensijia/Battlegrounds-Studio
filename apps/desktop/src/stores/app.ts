import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { ApiError, agentApi, dashboardApi, healthApi, wsUrl } from '../api'
import { i18n } from '../i18n'
import type { Dashboard, EventEnvelope, Health } from '../api/types'

type ConnectionState = 'connecting' | 'online' | 'offline'

export interface Toast {
  id: number
  message: string
  tone: 'info' | 'success' | 'error'
}

let toastId = 0

function tr(key: string): string {
  return i18n.global.t(key)
}

export const useAppStore = defineStore('app', () => {
  const health = ref<Health | null>(null)
  const dashboard = ref<Dashboard | null>(null)
  const loading = ref(false)
  const actionPending = ref<string | null>(null)
  const error = ref<string | null>(null)
  const connection = ref<ConnectionState>('connecting')
  const lastEvent = ref<EventEnvelope | null>(null)
  const toasts = ref<Toast[]>([])
  const eventsSeen = ref(0)

  let socket: WebSocket | null = null
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null
  let reconnectDelay = 1000
  let closedByApp = false

  const agent = computed(() => dashboard.value?.agent ?? null)
  const profile = computed(() => dashboard.value?.profile ?? null)
  const isOnline = computed(() => connection.value === 'online')

  function notify(message: string, tone: Toast['tone'] = 'info'): void {
    const id = ++toastId
    toasts.value.push({ id, message, tone })
    setTimeout(() => {
      toasts.value = toasts.value.filter((toast) => toast.id !== id)
    }, 5000)
  }

  function dismissToast(id: number): void {
    toasts.value = toasts.value.filter((toast) => toast.id !== id)
  }

  function describeError(err: unknown): string {
    if (err instanceof ApiError) {
      if (err.code === 'API_UNREACHABLE') {
        return tr('toasts.apiOffline')
      }
      return err.message
    }
    return err instanceof Error ? err.message : tr('toasts.unexpected')
  }

  async function refreshDashboard(quiet = false): Promise<void> {
    if (!quiet) loading.value = true
    try {
      const [nextDashboard, nextHealth] = await Promise.all([
        dashboardApi.get(),
        healthApi.get(),
      ])
      dashboard.value = nextDashboard
      health.value = nextHealth
      error.value = null
    } catch (err) {
      error.value = describeError(err)
      connection.value = 'offline'
    } finally {
      loading.value = false
    }
  }

  function scheduleReconnect(): void {
    if (closedByApp || reconnectTimer) return
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null
      connectEvents()
    }, reconnectDelay)
    reconnectDelay = Math.min(reconnectDelay * 2, 15_000)
  }

  function handleEvent(event: EventEnvelope): void {
    lastEvent.value = event
    eventsSeen.value += 1
    if (event.type === 'ws.ping') return
    if (
      event.type.startsWith('session.') ||
      event.type.startsWith('recording.') ||
      event.type.startsWith('agent.') ||
      event.type === 'config.updated' ||
      event.type === 'profile.activated'
    ) {
      void refreshDashboard(true)
    }
    if (event.type === 'session.ended') {
      notify(tr('toasts.sessionEnded'), 'success')
    }
    if (event.type === 'recording.failed') {
      notify(tr('toasts.recordingFailed'), 'error')
    }
  }

  function connectEvents(): void {
    if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) {
      return
    }
    connection.value = 'connecting'
    try {
      socket = new WebSocket(wsUrl)
    } catch {
      connection.value = 'offline'
      scheduleReconnect()
      return
    }
    socket.onopen = () => {
      connection.value = 'online'
      reconnectDelay = 1000
    }
    socket.onmessage = (message: MessageEvent<string>) => {
      try {
        const parsed = JSON.parse(message.data) as EventEnvelope
        handleEvent(parsed)
      } catch {
        // Ignore malformed frames; REST remains the source of truth.
      }
    }
    socket.onclose = () => {
      socket = null
      connection.value = 'offline'
      scheduleReconnect()
    }
    socket.onerror = () => {
      socket?.close()
    }
  }

  async function bootstrap(): Promise<void> {
    await refreshDashboard()
    connectEvents()
  }

  async function runAction(
    key: string,
    action: () => Promise<{ accepted?: boolean; message?: string } | void>,
    successMessage?: string,
  ): Promise<boolean> {
    actionPending.value = key
    try {
      const result = await action()
      if (result && 'accepted' in result && result.accepted === false) {
        notify(result.message ?? tr('toasts.actionRejected'), 'error')
        return false
      }
      if (successMessage) notify(successMessage, 'success')
      await refreshDashboard(true)
      return true
    } catch (err) {
      notify(describeError(err), 'error')
      return false
    } finally {
      actionPending.value = null
    }
  }

  const startAgent = () => runAction('start', () => agentApi.start(), tr('toasts.agentStarted'))
  const stopAgent = () => runAction('stop', () => agentApi.stop(), tr('toasts.agentStopped'))
  const rescanLogs = () =>
    runAction('rescan', () => agentApi.rescan(), tr('toasts.reconnecting'))

  return {
    health,
    dashboard,
    loading,
    actionPending,
    error,
    connection,
    lastEvent,
    toasts,
    eventsSeen,
    agent,
    profile,
    isOnline,
    notify,
    dismissToast,
    bootstrap,
    refreshDashboard,
    startAgent,
    stopAgent,
    rescanLogs,
    runAction,
    describeError,
    connectEvents,
    closeStream(): void {
      closedByApp = true
      socket?.close()
    },
  }
})

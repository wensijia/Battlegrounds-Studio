import { apiBase, request, requestWithTotal } from './client'
import type {
  AgentCommandResult,
  AgentStatus,
  Analysis,
  AnalysisRun,
  BrowseListing,
  BatchDeleteSessionsResult,
  ConfigPayload,
  Dashboard,
  DeleteSessionResult,
  DirectoriesPayload,
  DrivesPayload,
  GameEvent,
  Health,
  Highlight,
  LogDirDiscovery,
  LogDirValidation,
  LogsPayload,
  ObsPasswordResult,
  ObsTestResult,
  PlaybackPlan,
  Profile,
  ProfileList,
  Recording,
  ReplayTemplate,
  RuntimeConfig,
  SessionDetail,
  SessionSummary,
  TimeSpliceSelection,
  VideoAsset,
  VideoAssetDeleteResult,
  VideoTask,
  VideoTaskList,
  VideoTemplateDeleteResult,
  VideoTemplateDetail,
  VideoTemplateSummary,
} from './types'

export const healthApi = {
  get: () => request<Health>('/health'),
}

export const profileApi = {
  list: () => request<ProfileList>('/profiles'),
  create: (displayName: string) =>
    request<Profile>('/profiles', {
      method: 'POST',
      body: { display_name: displayName, settings: {} },
    }),
  rename: (id: string, displayName: string) =>
    request<Profile>(`/profiles/${id}`, {
      method: 'PATCH',
      body: { display_name: displayName },
    }),
  activate: (id: string) =>
    request<Profile>(`/profiles/${id}/activate`, { method: 'POST' }),
  remove: (id: string) =>
    request<{ message: string }>(`/profiles/${id}`, { method: 'DELETE' }),
}

export const logsApi = {
  list: (params: { limit?: number; level?: string; q?: string } = {}) => {
    const query = new URLSearchParams()
    query.set('limit', String(params.limit ?? 300))
    if (params.level) query.set('level', params.level)
    if (params.q) query.set('q', params.q)
    return request<LogsPayload>(`/logs?${query.toString()}`)
  },
}

export const dashboardApi = {
  get: () => request<Dashboard>('/dashboard'),
}

export const sessionApi = {
  list: (params: { limit?: number; offset?: number; recording_status?: string } = {}) => {
    const query = new URLSearchParams()
    query.set('limit', String(params.limit ?? 50))
    query.set('offset', String(params.offset ?? 0))
    if (params.recording_status) query.set('recording_status', params.recording_status)
    return requestWithTotal<SessionSummary[]>(`/sessions?${query.toString()}`)
  },
  get: (id: string) => request<SessionDetail>(`/sessions/${id}`),
  remove: (id: string, deleteFiles = false) =>
    request<DeleteSessionResult>(
      `/sessions/${id}${deleteFiles ? '?delete_files=true' : ''}`,
      { method: 'DELETE' },
    ),
  removeMany: (ids: string[], deleteFiles = false) =>
    request<BatchDeleteSessionsResult>('/sessions/batch-delete', {
      method: 'POST',
      body: { session_ids: ids, delete_files: deleteFiles },
    }),
  events: (id: string) => request<GameEvent[]>(`/sessions/${id}/events`),
}

export const analysisApi = {
  get: (sessionId: string) => request<Analysis>(`/sessions/${sessionId}/analysis`),
  timeline: (sessionId: string) => request<GameEvent[]>(`/sessions/${sessionId}/timeline`),
  run: (sessionId: string, force = true) =>
    request<AnalysisRun>(`/sessions/${sessionId}/analyze`, {
      method: 'POST',
      body: { force },
    }),
  updateHighlight: (
    highlightId: string,
    body: { start_ms?: number; end_ms?: number; status?: string },
  ) =>
    request<Highlight>(`/highlights/${highlightId}`, {
      method: 'PATCH',
      body,
    }),
}

export const recordingApi = {
  list: (params: { limit?: number; offset?: number } = {}) => {
    const query = new URLSearchParams()
    query.set('limit', String(params.limit ?? 50))
    query.set('offset', String(params.offset ?? 0))
    return requestWithTotal<Recording[]>(`/recordings?${query.toString()}`)
  },
  fileUrl: (id: string) => `${apiBase}/recordings/${id}/file`,
}

export const configApi = {
  get: () => request<ConfigPayload>('/config'),
  update: (values: Partial<RuntimeConfig>) =>
    request<ConfigPayload>('/config', { method: 'PATCH', body: values }),
}

export const agentApi = {
  status: () => request<AgentStatus>('/agent/status'),
  start: () => request<AgentCommandResult>('/agent/start', { method: 'POST' }),
  stop: () => request<AgentCommandResult>('/agent/stop', { method: 'POST' }),
  rescan: () => request<AgentCommandResult>('/agent/rescan', { method: 'POST' }),
  logSources: () => request<LogDirDiscovery>('/agent/log-sources'),
  validateLogSource: (path: string) =>
    request<LogDirValidation>('/agent/log-sources/validate', {
      method: 'POST',
      body: { path },
    }),
  testObs: () => request<ObsTestResult>('/agent/obs/test', { method: 'POST' }),
  setObsPassword: (password: string) =>
    request<ObsPasswordResult>('/agent/obs/password', {
      method: 'PUT',
      body: { password },
    }),
}

export const systemApi = {
  directories: () => request<DirectoriesPayload>('/system/directories'),
  drives: () => request<DrivesPayload>('/system/drives'),
  browse(path?: string, extensions?: string) {
    const params = new URLSearchParams()
    if (path) params.set('path', path)
    if (extensions) params.set('extensions', extensions)
    const query = params.toString()
    return request<BrowseListing>(`/system/browse${query ? `?${query}` : ''}`)
  },
}

export { apiBase, ApiError, wsUrl } from './client'


export const videoApi = {
  create(payload: {
    session_id: string
    task_type: 'FULL_MATCH' | 'SHORT'
    orientation: 'LANDSCAPE' | 'PORTRAIT'
    template_id?: string
    highlight_id?: string | null
    bgm_paths?: string[]
    force?: boolean
    time_splice?: TimeSpliceSelection
  }) {
    return request<VideoTask>('/videos/tasks', {
      method: 'POST',
      body: payload,
    })
  },
  templates() {
    return request<VideoTemplateSummary[]>('/videos/templates')
  },
  template(id: string) {
    return request<VideoTemplateDetail>(`/videos/templates/${encodeURIComponent(id)}`)
  },
  saveTemplate(id: string, template: ReplayTemplate) {
    return request<VideoTemplateDetail>(`/videos/templates/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: template,
    })
  },
  deleteTemplate(id: string) {
    return request<VideoTemplateDeleteResult>(
      `/videos/templates/${encodeURIComponent(id)}`,
      { method: 'DELETE' },
    )
  },
  playbackPlan(sessionId: string, templateId: string) {
    const query = `?template_id=${encodeURIComponent(templateId)}`
    return request<PlaybackPlan>(
      `/sessions/${encodeURIComponent(sessionId)}/playback-plan${query}`,
    )
  },
  generatePlaybackPlan(sessionId: string, templateId: string) {
    return request<PlaybackPlan>(
      `/sessions/${encodeURIComponent(sessionId)}/playback-plan`,
      { method: 'POST', body: { template_id: templateId } },
    )
  },
  savePlaybackPlan(
    sessionId: string,
    templateId: string,
    segments: Array<{
      source_start_ms: number
      source_end_ms: number
      speed: number
      locked: boolean
    }>,
  ) {
    return request<PlaybackPlan>(
      `/sessions/${encodeURIComponent(sessionId)}/playback-plan`,
      { method: 'PUT', body: { template_id: templateId, segments } },
    )
  },
  tasks(sessionId?: string) {
    const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ''
    return request<VideoTaskList>(`/videos/tasks${query}`)
  },
  task(id: string) {
    return request<VideoTask>(`/videos/tasks/${id}`)
  },
  retry(id: string) {
    return request<VideoTask>(`/videos/tasks/${id}/retry`, { method: 'POST' })
  },
  cancel(id: string) {
    return request<VideoTask>(`/videos/tasks/${id}/cancel`, { method: 'POST' })
  },
  assets(sessionId?: string) {
    const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ''
    return request<VideoAsset[]>(`/videos/assets${query}`)
  },
  remove(id: string, deleteFiles = false) {
    const query = deleteFiles ? '?delete_files=true' : ''
    return request<VideoAssetDeleteResult>(
      `/videos/assets/${encodeURIComponent(id)}${query}`,
      { method: 'DELETE' },
    )
  },
  fileUrl(id: string) {
    return `${apiBase}/videos/assets/${id}/file`
  },
  coverUrl(id: string) {
    return `${apiBase}/videos/assets/${id}/cover`
  },
}

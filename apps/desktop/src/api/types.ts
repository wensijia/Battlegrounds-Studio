export interface Health {
  status: string
  version: string
  time: string
  database: string
  data_root: string
  agent_running: boolean
  obs_mode: string
}

export interface Profile {
  id: string
  display_name: string
  avatar_path: string | null
  is_active: boolean
  settings: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface ProfileList {
  items: Profile[]
  active_profile_id: string | null
  max_profiles: number
}

export interface ObsStatus {
  mode: string
  configured: boolean
  connected: boolean
  recording: boolean
  server_version: string | null
  last_error: string | null
  mock: boolean
}

export interface LogSource {
  path: string | null
  exists: boolean
  offset_bytes: number
  file_size: number
  last_line_at: string | null
  status: string
  detail: string | null
}

export interface AgentStatus {
  running: boolean
  enabled: boolean
  state: string
  game_process_detected: boolean
  game_process_names: string[]
  active_profile_id: string | null
  active_session_id: string | null
  obs: ObsStatus
  log_source: LogSource
  last_error: string | null
  started_at: string | null
  updated_at: string | null
}

export interface LogDirCandidate {
  path: string
  exists: boolean
  writable: boolean
  source: string
  confidence: number
  has_power_log: boolean
}

export interface LogDirDiscovery {
  candidates: LogDirCandidate[]
  selected: string | null
  manual_override: string | null
}

export interface LogDirValidation {
  path: string
  exists: boolean
  has_power_log: boolean
  message: string
}

export interface ObsTestResult {
  connected: boolean
  server_version: string | null
  error: string | null
  mode: string
}

export interface ObsPasswordResult {
  stored: boolean
  secret_name: string
}

export interface AgentCommandResult {
  accepted: boolean
  message: string
}

export interface DiskUsage {
  total_bytes: number
  used_bytes: number
  free_bytes: number
  percent_used: number
}

export interface SessionSummary {
  id: string
  profile_id: string
  game_mode: string
  started_at: string
  ended_at: string | null
  result_rank: number | null
  hero_id: string | null
  hero_name: string | null
  recording_status: string
  analysis_status: string
  source: string
  confidence: number
  stop_reason: string | null
  error_message: string | null
}

export interface Recording {
  id: string
  session_id: string
  profile_id: string
  source_path: string | null
  output_path: string | null
  duration_ms: number | null
  file_size: number | null
  codec: string | null
  resolution: string | null
  fps: number | null
  status: string
  source: string
  file_exists: boolean
  started_at: string | null
  ended_at: string | null
  error_message: string | null
}

export interface DeleteSessionResult {
  message: string
  files_deleted: number
  file_errors: string[]
}

export interface SessionDetail extends SessionSummary {
  recording: Recording | null
  event_counts: Record<string, number>
  highlights: number
}

export interface GameEvent {
  id: string
  session_id: string
  event_type: string
  event_time: string
  recording_time_ms: number | null
  video_time_ms: number | null
  source: string
  confidence: number
  payload: Record<string, unknown>
  parser_version: string
  is_key: boolean
  evidence_level: string
  verification_status: string
  raw_reference?: string | null
  source_line_no?: number | null
  raw_line?: string | null
  created_at: string
}

export interface Highlight {
  id: string
  session_id: string
  start_ms: number
  end_ms: number
  duration_ms: number
  score: number
  category: string | null
  highlight_type: string | null
  title: string | null
  reason: string | null
  status: string
  event_ids: string[]
  confidence: number
  selected: boolean
  edited_at: string | null
  metadata: Record<string, unknown>
}

export interface AnalysisRun {
  id: string
  profile_id: string
  session_id: string
  status: string
  trigger_kind: string
  parser_version: string
  retry_count: number
  started_at: string | null
  completed_at: string | null
  stats: Record<string, unknown> | null
  error_code: string | null
  error_message: string | null
}

export interface Analysis {
  session_id: string
  analysis_status: string
  highlight_score: number
  summary: Record<string, unknown>
  run: AnalysisRun | null
  highlights: Highlight[]
}

export interface ScoringRules {
  weights: Record<string, number>
  options: Record<string, number>
}

export interface DashboardStats {
  sessions_total: number
  sessions_today: number
  recordings_total: number
  recordings_today: number
  storage_bytes: number
  last_session_at: string | null
}

export interface DashboardWarning {
  code: string
  message: string
}

export interface Dashboard {
  profile: Profile | null
  profiles_total: number
  stats: DashboardStats
  agent: AgentStatus
  disk: DiskUsage
  recent_sessions: SessionSummary[]
  recent_recordings: Recording[]
  warnings: DashboardWarning[]
}

export interface RuntimeConfig {
  capture_auto_record: boolean
  capture_fallback_record: boolean
  capture_fallback_seconds: number
  capture_poll_seconds: number
  capture_post_game_max_wait_seconds: number
  capture_log_dir: string | null
  privacy_keep_raw_lines: boolean
  ui_theme: string
}

export interface ConfigPayload {
  values: RuntimeConfig
  defaults: RuntimeConfig
  editable: boolean
  environment: string
  data_root: string
  obs_mode: string
  agent_enabled: boolean
}

export interface DirectoryInfo {
  key: string
  label: string
  path: string
  exists: boolean
  writable: boolean
  file_count: number
  size_bytes: number
}

export interface DirectoriesPayload {
  data_root: string
  directories: DirectoryInfo[]
}

export interface EventEnvelope {
  id?: string
  type: string
  payload: Record<string, unknown>
  ts?: string
}

export interface ApiErrorBody {
  error?: {
    code?: string
    message?: string
    details?: Record<string, unknown> | null
  }
  request_id?: string | null
}


export interface LogEntry {
  time: string | null
  level: string
  event: string
  logger: string
  detail: string
  raw: string
}

export interface LogsPayload {
  path: string
  entries: LogEntry[]
  total: number
  truncated: boolean
}


export interface VideoTask {
  id: string
  profile_id: string
  session_id: string
  task_type: 'FULL_MATCH' | 'SHORT' | 'COVER'
  status: 'QUEUED' | 'RUNNING' | 'COMPLETED' | 'FAILED' | 'CANCELLED'
  progress: number
  progress_message: string | null
  retry_count: number
  orientation: 'LANDSCAPE' | 'PORTRAIT'
  template_version: string
  highlight_id: string | null
  timeline_json: Record<string, unknown>
  params_json: Record<string, unknown>
  output_path: string | null
  cancel_requested: boolean
  error_code: string | null
  error_message: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
  updated_at: string
}

export interface VideoAsset {
  id: string
  profile_id: string
  session_id: string | null
  video_task_id: string | null
  video_type: 'FULL_MATCH' | 'SHORT'
  file_path: string
  duration_ms: number | null
  resolution: string | null
  file_size: number | null
  title: string | null
  description: string | null
  tags_json: string[]
  orientation: 'LANDSCAPE' | 'PORTRAIT'
  cover_path: string | null
  review_status: string
  quality_status: string | null
  quality_report_json: Record<string, unknown>
  file_exists: boolean
  cover_exists: boolean
  created_at: string
  updated_at: string
}

export interface VideoTaskList { items: VideoTask[]; total: number }

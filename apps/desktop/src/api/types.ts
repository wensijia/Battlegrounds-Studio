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

export interface ToolingStatus {
  ffmpeg: string | null
  ffprobe: string | null
  missing: string[]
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
  tools: ToolingStatus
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

export interface BatchDeleteSessionsResult {
  message: string
  requested: number
  deleted: number
  deleted_ids: string[]
  missing_ids: string[]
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
  capture_post_game_delay_seconds: number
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

export interface BrowseEntry {
  name: string
  path: string
  size: number | null
}

export interface BrowseListing {
  path: string
  parent: string | null
  directories: BrowseEntry[]
  files: BrowseEntry[]
}

export interface DriveEntry {
  name: string
  path: string
  label: string
  kind: string
}

export interface DrivesPayload {
  drives: DriveEntry[]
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
  template_id: string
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
  template_id: string | null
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

export interface VideoTemplateSummary {
  id: string
  name: string
  version: string
  description: string
  opening_ms: number
  interaction_ms: number
  outro_ms: number
  target_lufs: number
  true_peak_db: number
  fps: number
  encoder: string
  builtin: boolean
  is_override: boolean
  speed_enabled: boolean
  speed_uniform_enabled: boolean
  speed_uniform_speed: number
  speed_strategy: SpeedStrategy
  target_duration_ms: number | null
  time_splice_enabled: boolean
  time_splice_max_segments: number
  time_splice_default_gap_mode: TimeSpliceGapMode
  time_splice_default_gap_speed: number
}

export interface TemplateTextStyle {
  font: string
  size: number
  color: string
  bold: boolean
  outline: number
  outline_color: string
  shadow: number
  shadow_color: string
  opacity: number
  line_spacing: number
  letter_spacing: number
  align: 'left' | 'center' | 'right'
}

export interface TemplateTextLine extends TemplateTextStyle {
  text: string
}

export type TemplateAnchor = 'top-left' | 'top-right' | 'bottom-left' | 'bottom-right'

export interface TemplateOpening {
  enabled: boolean
  duration_ms: number
  background: 'game_frame' | 'color'
  background_frame_ms: number
  background_color: string
  dim: number
  blur: number
  block_offset_y: number
  fade_in_ms: number
  fade_out_ms: number
  brand_image: string | null
  brand_position: TemplateAnchor
  brand_width: number
  brand_opacity: number
  lines: TemplateTextLine[]
}

export interface TemplateBody {
  scale_mode: 'fit'
  background_color: string
  preserve_game_ui: boolean
  allow_picture_in_picture: boolean
  color_grade: boolean
}

export interface TemplateHudFields {
  nickname: boolean
  date: boolean
  match_no: boolean
  brand: boolean
}

export interface TemplateHud {
  enabled: boolean
  opacity: number
  position: TemplateAnchor
  margin_px: number
  font: string
  size: number
  color: string
  outline: number
  fields: TemplateHudFields
}

export interface TemplateInteraction {
  enabled: boolean
  duration_ms: number
  background: 'last_frame' | 'color'
  background_color: string
  dim: number
  blur: number
  block_offset_y: number
  fade_in_ms: number
  fade_out_ms: number
  lines: TemplateTextLine[]
}

export interface TemplateOutro {
  enabled: boolean
  mode: 'none' | 'generated' | 'image' | 'video'
  asset_path: string | null
  duration_ms: number
  fade_out_ms: number
  hard_cut: boolean
  dim: number
  lines: TemplateTextLine[]
}

export interface TemplateCover {
  enabled: boolean
  title_override: string
  subtitle_override: string
  show_brand: boolean
  brand_badge: string
  brand_text: string
  show_hero: boolean
  show_rank: boolean
  show_duration: boolean
  show_date: boolean
  show_evidence: boolean
  evidence_text: string
  background_top: string
  background_bottom: string
  accent_color: string
  title_color: string
  text_color: string
  footer_color: string
}

export interface TemplateAudioTrack {
  id: string
  kind: 'source' | 'bgm' | 'voice'
  enabled: boolean
  path: string | null
  volume: number
  start_ms: number
  end_ms: number | null
  fade_in_ms: number
  fade_out_ms: number
  loop: boolean
  ducking: boolean
}

export interface TemplateDucking {
  enabled: boolean
  threshold: number
  ratio: number
  attack_ms: number
  release_ms: number
}

export interface TemplateAudio {
  target_lufs: number
  true_peak_db: number
  lra: number
  sample_rate: number
  channels: number
  bitrate: string
  tracks: TemplateAudioTrack[]
  ducking: TemplateDucking
}

export interface TemplateOutput {
  container: 'mp4'
  video_codec: 'h264'
  encoder: 'auto' | 'h264_nvenc' | 'libx264'
  fallback_encoder: 'libx264'
  width: number
  height: number
  fps: number
  video_bitrate_mbps: number
  max_bitrate_mbps: number
  pixel_format: 'yuv420p' | 'yuv420p10le'
  fade_to_black_ms: number
  allow_upscale: boolean
}

export type SpeedStrategy =
  | 'CONTENT_FIRST'
  | 'TARGET_DURATION'
  | 'UNIFORM_SPEED'
  | 'TIME_SPLICE'

export type SpeedSegmentType =
  | 'BODY'
  | 'RECRUIT_KEY'
  | 'RECRUIT_NORMAL'
  | 'RECRUIT_THINKING'
  | 'IDLE'
  | 'COMBAT_NORMAL'
  | 'COMBAT_KEY'
  | 'COMBAT_RESULT'
  | 'FINAL_COMBAT'
  | 'TIME_SPLICE_KEEP'
  | 'TIME_SPLICE_GAP'

export interface TemplateSpeedProfile {
  key_recruit: number
  recruit: number
  thinking: number
  idle: number
  combat: number
  key_combat: number
  final_combat: number
  result: number
}

export interface TemplateSpeedAudio {
  duck_from_speed: number
  duck_db: number
  mute_from_speed: number
}

export interface TemplateSpeedUniform {
  enabled: boolean
  speed: number
}

export interface TemplateSpeed {
  enabled: boolean
  uniform: TemplateSpeedUniform
  strategy: SpeedStrategy
  target_duration_ms: number | null
  protect_key_events: boolean
  protect_combats: boolean
  context_before_ms: number
  context_after_ms: number
  thinking_after_ms: number
  idle_after_ms: number
  result_hold_ms: number
  max_speed: number
  profiles: TemplateSpeedProfile
  audio: TemplateSpeedAudio
}

export interface PlaybackSegment {
  index: number
  source_start_ms: number
  source_end_ms: number
  output_start_ms: number
  output_end_ms: number
  speed: number
  segment_type: SpeedSegmentType
  protected: boolean
  protection_reason: string | null
  speed_reason: string
  event_refs: string[]
  locked: boolean
}

export interface PlaybackWarning {
  code: string
  detail: Record<string, number | string | boolean | null>
}

export interface PlaybackPlan {
  version: string
  session_id: string
  template_id: string
  template_version: string
  strategy: SpeedStrategy
  target_duration_ms: number | null
  source_duration_ms: number
  lead_in_ms: number
  tail_ms: number
  body_output_ms: number
  output_duration_ms: number
  reachable: boolean
  warnings: PlaybackWarning[]
  segments: PlaybackSegment[]
  generated_at: string
  stale: boolean
}

export type TimeSpliceGapMode = 'FAST_FORWARD' | 'REMOVE'

export interface TimeSpliceSpec {
  enabled: boolean
  max_segments: number
  default_gap_mode: TimeSpliceGapMode
  default_gap_speed: number
}

export interface TimeSpliceRange {
  start_ms: number
  end_ms: number
}

export interface TimeSpliceGapPolicy {
  start_ms: number
  end_ms: number
  mode: TimeSpliceGapMode
  speed?: number
}

export interface TimeSpliceSelection {
  ranges: TimeSpliceRange[]
  gaps?: TimeSpliceGapPolicy[]
  /** Legacy fallback used when ``gaps`` is omitted or a gap has no speed. */
  gap_mode?: TimeSpliceGapMode
  gap_speed?: number
}

export interface ReplayTemplate {
  id: string
  name: string
  version: string
  description: string
  orientation: 'LANDSCAPE'
  opening: TemplateOpening
  body: TemplateBody
  hud: TemplateHud
  interaction: TemplateInteraction
  outro: TemplateOutro
  cover: TemplateCover
  audio: TemplateAudio
  output: TemplateOutput
  speed: TemplateSpeed
  time_splice: TimeSpliceSpec
}

export interface VideoTemplateDetail {
  template: ReplayTemplate
  is_override: boolean
}

export interface VideoTemplateDeleteResult {
  message: string
  reverted_to_builtin: boolean
}

export interface VideoAssetDeleteResult {
  message: string
  files_deleted: number
  file_errors: string[]
}

import { useI18n } from 'vue-i18n'
import { titleCase } from '../utils/format'

type LabelGroup =
  | 'logStatus'
  | 'recording'
  | 'analysis'
  | 'highlightStatus'
  | 'analysisTrigger'
  | 'source'
  | 'stopReason'
  | 'event'
  | 'evidence'
  | 'verification'
  | 'theme'
  | 'obsMode'
  | 'taskStatus'
  | 'segmentType'

export function useLabels() {
  const { t, te } = useI18n()

  function label(group: LabelGroup, value: string | null | undefined): string {
    if (!value) return '—'
    const key = `labels.${group}.${value}`
    return te(key) ? t(key) : titleCase(value)
  }

  /** Render pipeline progress messages are stored as stable English codes. */
  const VIDEO_PROGRESS_KEYS: Record<string, string> = {
    queued: 'queued',
    'retry queued': 'retryQueued',
    preparing: 'preparing',
    'timeline ready': 'timelineReady',
    'starting ffmpeg': 'startingFfmpeg',
    encoding: 'encoding',
    finalizing: 'finalizing',
    completed: 'completed',
    failed: 'failed',
    cancelled: 'cancelled',
    'recovered after restart': 'recovered',
  }

  function videoProgress(value: string | null | undefined): string {
    if (!value) return '—'
    const suffix = VIDEO_PROGRESS_KEYS[value]
    if (!suffix) return value
    const key = `labels.videoProgress.${suffix}`
    return te(key) ? t(key) : value
  }

  return {
    label,
    videoProgress,
    recordingStatus: (value: string | null | undefined) => label('recording', value),
    analysisStatus: (value: string | null | undefined) => label('analysis', value),
    highlightStatus: (value: string | null | undefined) => label('highlightStatus', value),
    analysisTrigger: (value: string | null | undefined) => label('analysisTrigger', value),
    source: (value: string | null | undefined) => label('source', value),
    stopReason: (value: string | null | undefined) => label('stopReason', value),
    eventType: (value: string) => label('event', value),
    evidence: (value: string | null | undefined) => label('evidence', value),
    verification: (value: string | null | undefined) => label('verification', value),
    logStatus: (value: string | null | undefined) => label('logStatus', value),
    theme: (value: string | null | undefined) => label('theme', value),
    obsMode: (value: string | null | undefined) => label('obsMode', value),
    taskStatus: (value: string | null | undefined) => label('taskStatus', value),
    segmentType: (value: string | null | undefined) => label('segmentType', value),
  }
}

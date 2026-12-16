<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import EmptyState from '../components/EmptyState.vue'
import PageHeader from '../components/PageHeader.vue'
import StatusPill from '../components/StatusPill.vue'
import { ApiError, videoApi } from '../api'
import type {
  ReplayTemplate,
  TemplateAudioTrack,
  TemplateTextLine,
  VideoTemplateSummary,
} from '../api/types'
import { formatDuration } from '../utils/format'

type LineSection = 'opening' | 'interaction' | 'outro'
type DeleteState = 'none' | 'revert' | 'delete'

const { t } = useI18n()

const templates = ref<VideoTemplateSummary[]>([])
const selectedId = ref<string | null>(null)
const loaded = ref(false)
const isNew = ref(false)
const detailIsOverride = ref(false)
const draft = ref<ReplayTemplate>(blankTemplate())
const loading = ref(true)
const detailLoading = ref(false)
const saving = ref(false)
const error = ref<string | null>(null)
const message = ref<string | null>(null)
const deleteState = ref<DeleteState>('none')
const deleteBusy = ref(false)
const jsonOpen = ref(false)
const jsonText = ref('')
const jsonError = ref<string | null>(null)
const createOpen = ref(false)
const createId = ref('')
const createName = ref('')
const createError = ref<string | null>(null)

const currentSummary = computed(() =>
  templates.value.find((item) => item.id === selectedId.value),
)
const canDelete = computed(() => loaded.value && !isNew.value && detailIsOverride.value)
const deleteLabel = computed(() =>
  currentSummary.value?.builtin
    ? t('templatesView.deleteBuiltin')
    : t('templatesView.deleteCustom'),
)

const targetMinutes = computed<number>({
  get: () =>
    draft.value.speed.target_duration_ms
      ? Math.round(draft.value.speed.target_duration_ms / 60000)
      : 0,
  set: (value) => {
    const minutes = Number(value)
    draft.value.speed.target_duration_ms =
      Number.isFinite(minutes) && minutes > 0 ? Math.round(minutes * 60000) : null
  },
})

function syncSpeedMode(mode: 'segmented' | 'uniform'): void {
  if (mode === 'segmented' && draft.value.speed.enabled) {
    draft.value.speed.uniform.enabled = false
    draft.value.time_splice.enabled = false
  } else if (mode === 'uniform' && draft.value.speed.uniform.enabled) {
    draft.value.speed.enabled = false
    draft.value.time_splice.enabled = false
  }
}

function syncTimeSpliceMode(): void {
  if (draft.value.time_splice.enabled) {
    draft.value.speed.enabled = false
    draft.value.speed.uniform.enabled = false
  }
}

function textLine(text: string, size: number, color: string): TemplateTextLine {
  return {
    text,
    font: 'Microsoft YaHei',
    size,
    color,
    bold: false,
    outline: 6,
    outline_color: '#FF1A1020',
    shadow: 3,
    shadow_color: '#99000000',
    opacity: 1,
    line_spacing: 12,
    letter_spacing: 1,
    align: 'center',
  }
}

function blankTemplate(): ReplayTemplate {
  return {
    id: '',
    name: '',
    version: '1.0.0',
    description: '',
    orientation: 'LANDSCAPE',
    opening: {
      enabled: true,
      duration_ms: 4500,
      background: 'game_frame',
      background_frame_ms: 0,
      background_color: '#0B0D11',
      dim: 0.42,
      blur: 3,
      block_offset_y: -40,
      fade_in_ms: 500,
      fade_out_ms: 400,
      brand_image: null,
      brand_position: 'bottom-right',
      brand_width: 168,
      brand_opacity: 0.9,
      lines: [textLine('{hero}', 128, '#FF7AC8')],
    },
    body: {
      scale_mode: 'fit',
      background_color: '#000000',
      preserve_game_ui: true,
      allow_picture_in_picture: false,
      color_grade: false,
    },
    hud: {
      enabled: true,
      opacity: 0.5,
      position: 'top-right',
      margin_px: 48,
      font: 'Microsoft YaHei',
      size: 26,
      color: '#F4F4F4',
      outline: 0,
      fields: { nickname: true, date: true, match_no: true, brand: true },
    },
    interaction: {
      enabled: true,
      duration_ms: 1500,
      background: 'last_frame',
      background_color: '#0B0D11',
      dim: 0.5,
      blur: 2,
      block_offset_y: 0,
      fade_in_ms: 260,
      fade_out_ms: 220,
      lines: [textLine('感谢观看 · 喜欢的话记得点赞', 64, '#FF7AC8')],
    },
    outro: {
      enabled: true,
      mode: 'generated',
      asset_path: null,
      duration_ms: 5500,
      fade_out_ms: 900,
      hard_cut: true,
      dim: 0.35,
      lines: [textLine('感谢观看', 88, '#FF7AC8')],
    },
    cover: {
      enabled: true,
      title_override: '',
      subtitle_override: '',
      show_brand: true,
      brand_badge: 'B',
      brand_text: 'BATTLEGROUNDS STUDIO',
      show_hero: true,
      show_rank: true,
      show_duration: true,
      show_date: true,
      show_evidence: true,
      evidence_text: '由 Power.log 与本地录像生成 · 事件证据分级',
      background_top: '#0C0E12',
      background_bottom: '#261F16',
      accent_color: '#F0B44A',
      title_color: '#FFFFFF',
      text_color: '#D6D0C4',
      footer_color: '#949088',
    },
    audio: {
      target_lufs: -14,
      true_peak_db: -1,
      lra: 11,
      sample_rate: 48000,
      channels: 2,
      bitrate: '192k',
      tracks: [
        {
          id: 'game',
          kind: 'source',
          enabled: true,
          path: null,
          volume: 1,
          start_ms: 0,
          end_ms: null,
          fade_in_ms: 0,
          fade_out_ms: 0,
          loop: false,
          ducking: false,
        },
        {
          id: 'bgm_a',
          kind: 'bgm',
          enabled: false,
          path: null,
          volume: 0.24,
          start_ms: 0,
          end_ms: null,
          fade_in_ms: 1800,
          fade_out_ms: 2000,
          loop: true,
          ducking: true,
        },
      ],
      ducking: {
        enabled: true,
        threshold: 0.05,
        ratio: 6,
        attack_ms: 200,
        release_ms: 600,
      },
    },
    output: {
      container: 'mp4',
      video_codec: 'h264',
      encoder: 'auto',
      fallback_encoder: 'libx264',
      width: 1920,
      height: 1080,
      fps: 30,
      video_bitrate_mbps: 10,
      max_bitrate_mbps: 12,
      pixel_format: 'yuv420p',
      fade_to_black_ms: 1000,
      allow_upscale: false,
    },
    time_splice: {
      enabled: false,
      max_segments: 8,
      default_gap_mode: 'FAST_FORWARD',
      default_gap_speed: 2,
    },
    speed: {
      enabled: false,
      uniform: {
        enabled: true,
        speed: 2,
      },
      strategy: 'TARGET_DURATION',
      target_duration_ms: 600000,
      protect_key_events: true,
      protect_combats: true,
      context_before_ms: 3000,
      context_after_ms: 3000,
      thinking_after_ms: 12000,
      idle_after_ms: 30000,
      result_hold_ms: 8000,
      max_speed: 8,
      profiles: {
        key_recruit: 1,
        recruit: 2,
        thinking: 3,
        idle: 5,
        combat: 1,
        key_combat: 1,
        final_combat: 1,
        result: 1,
      },
      audio: {
        duck_from_speed: 3,
        duck_db: -6,
        mute_from_speed: 5,
      },
    },
  }
}

function clone(value: ReplayTemplate): ReplayTemplate {
  return JSON.parse(JSON.stringify(value)) as ReplayTemplate
}

function normalizeTemplate(value: ReplayTemplate): ReplayTemplate {
  const template = clone(value)
  const defaults = blankTemplate()
  template.cover = { ...defaults.cover, ...(template.cover ?? {}) }
  template.time_splice = { ...defaults.time_splice, ...(template.time_splice ?? {}) }
  if (typeof template.outro.enabled !== 'boolean') {
    template.outro.enabled = template.outro.mode !== 'none'
  }
  if (template.outro.mode === 'none') {
    template.outro.enabled = false
    template.outro.mode = 'generated'
  }
  return template
}

function trimOrNull(value: string | null): string | null {
  const trimmed = (value ?? '').trim()
  return trimmed === '' ? null : trimmed
}

function describe(err: unknown, fallback: string): string {
  if (!(err instanceof ApiError)) return fallback
  const details = err.details as
    | { errors?: Array<{ loc?: unknown[]; msg?: string }> }
    | null
    | undefined
  const first = details?.errors?.[0]
  if (first?.msg) {
    const location = Array.isArray(first.loc)
      ? first.loc.filter((part) => part !== 'body' && part !== 'query').join('.')
      : ''
    return location ? `${location}: ${first.msg}` : first.msg
  }
  return err.message
}

function badgeLabel(item: VideoTemplateSummary): string {
  if (!item.builtin) return t('templatesView.customBadge')
  return item.is_override ? t('templatesView.overrideBadge') : t('templatesView.builtinBadge')
}

function cssColor(value: string): string {
  if (/^#[0-9a-fA-F]{8}$/.test(value)) {
    return `#${value.slice(3)}${value.slice(1, 3)}`
  }
  return value
}

function setEndMs(track: TemplateAudioTrack, event: Event): void {
  const raw = (event.target as HTMLInputElement).value
  track.end_ms = raw === '' ? null : Number(raw)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    templates.value = await videoApi.templates()
    const preferred =
      selectedId.value && templates.value.some((item) => item.id === selectedId.value)
        ? selectedId.value
        : (templates.value[0]?.id ?? null)
    if (preferred) {
      await loadDetail(preferred)
    } else {
      selectedId.value = null
      loaded.value = false
    }
  } catch (err) {
    error.value = describe(err, t('templatesView.loadFailed'))
  } finally {
    loading.value = false
  }
}

async function loadDetail(id: string): Promise<void> {
  detailLoading.value = true
  error.value = null
  try {
    const detail = await videoApi.template(id)
    selectedId.value = id
    draft.value = normalizeTemplate(detail.template)
    detailIsOverride.value = detail.is_override
    isNew.value = false
    loaded.value = true
    syncJson()
  } catch (err) {
    error.value = describe(err, t('templatesView.detailFailed'))
    loaded.value = false
  } finally {
    detailLoading.value = false
  }
}

function select(id: string): void {
  if (id === selectedId.value && loaded.value && !isNew.value) return
  void loadDetail(id)
}

function openCreate(): void {
  createOpen.value = true
  createId.value = ''
  createName.value = draft.value.name ? `${draft.value.name} 副本` : ''
  createError.value = null
}

function cancelCreate(): void {
  createOpen.value = false
  createError.value = null
}

function confirmCreate(): void {
  const id = createId.value.trim()
  const name = createName.value.trim()
  if (!/^[a-z0-9_]{1,64}$/.test(id)) {
    createError.value = t('templatesView.invalidId')
    return
  }
  if (templates.value.some((item) => item.id === id)) {
    createError.value = t('templatesView.exists')
    return
  }
  if (!name) {
    createError.value = t('templatesView.nameRequired')
    return
  }
  const base = loaded.value ? clone(draft.value) : blankTemplate()
  base.id = id
  base.name = name
  base.version = '1.0.0'
  draft.value = base
  selectedId.value = null
  detailIsOverride.value = false
  isNew.value = true
  loaded.value = true
  message.value = null
  error.value = null
  createOpen.value = false
  syncJson()
}

function resetDraft(): void {
  const fallbackId = isNew.value ? templates.value[0]?.id : selectedId.value
  if (fallbackId) {
    void loadDetail(fallbackId)
    return
  }
  draft.value = blankTemplate()
  selectedId.value = null
  isNew.value = false
  loaded.value = false
  syncJson()
}

function addLine(section: LineSection): void {
  const lines = draft.value[section].lines
  const limit = section === 'outro' ? 4 : section === 'interaction' ? 4 : 6
  if (lines.length >= limit) return
  const last = lines[lines.length - 1]
  lines.push(last ? { ...last, text: '新文字' } : textLine('新文字', 48, '#FFFFFF'))
}

function removeLine(section: LineSection, index: number): void {
  if (draft.value[section].lines.length <= 1) return
  draft.value[section].lines.splice(index, 1)
}

function normalizedDraft(): ReplayTemplate {
  const payload = clone(draft.value)
  payload.id = payload.id.trim()
  payload.name = payload.name.trim()
  payload.opening.brand_image = trimOrNull(payload.opening.brand_image)
  payload.outro.asset_path = trimOrNull(payload.outro.asset_path)
  payload.cover.title_override = payload.cover.title_override.trim()
  payload.cover.subtitle_override = payload.cover.subtitle_override.trim()
  payload.audio.tracks.forEach((track) => {
    track.path = trimOrNull(track.path)
    if (track.kind === 'bgm') {
      track.enabled = false
      track.path = null
    }
  })
  return payload
}

async function save(): Promise<void> {
  const payload = normalizedDraft()
  if (!payload.id) {
    error.value = t('templatesView.idRequired')
    return
  }
  if (!payload.name) {
    error.value = t('templatesView.nameRequired')
    return
  }
  if (isNew.value && templates.value.some((item) => item.id === payload.id)) {
    error.value = t('templatesView.exists')
    return
  }
  saving.value = true
  error.value = null
  message.value = null
  try {
    const detail = await videoApi.saveTemplate(payload.id, payload)
    selectedId.value = payload.id
    draft.value = normalizeTemplate(detail.template)
    detailIsOverride.value = detail.is_override
    isNew.value = false
    templates.value = await videoApi.templates()
    syncJson()
    message.value = t('templatesView.saved')
  } catch (err) {
    error.value = describe(err, t('templatesView.saveFailed'))
  } finally {
    saving.value = false
  }
}

function openDelete(): void {
  deleteState.value = currentSummary.value?.builtin ? 'revert' : 'delete'
}

async function confirmDelete(): Promise<void> {
  if (!selectedId.value || isNew.value) return
  deleteBusy.value = true
  error.value = null
  message.value = null
  try {
    const result = await videoApi.deleteTemplate(selectedId.value)
    const removedId = selectedId.value
    templates.value = await videoApi.templates()
    deleteState.value = 'none'
    message.value = result.reverted_to_builtin
      ? t('templatesView.reverted')
      : t('templatesView.deleted')
    if (result.reverted_to_builtin) {
      await loadDetail(removedId)
    } else {
      const next = templates.value[0]
      selectedId.value = null
      loaded.value = false
      if (next) await loadDetail(next.id)
    }
  } catch (err) {
    error.value = describe(err, t('templatesView.deleteFailed'))
  } finally {
    deleteBusy.value = false
  }
}

function syncJson(): void {
  jsonText.value = JSON.stringify(draft.value, null, 2)
  jsonError.value = null
}

function toggleJson(): void {
  jsonOpen.value = !jsonOpen.value
  if (jsonOpen.value) syncJson()
}

function isTemplateShape(value: unknown): value is ReplayTemplate {
  if (typeof value !== 'object' || value === null) return false
  const candidate = value as Partial<ReplayTemplate>
  return (
    typeof candidate.id === 'string' &&
    typeof candidate.name === 'string' &&
    typeof candidate.opening === 'object' &&
    Array.isArray(candidate.opening?.lines) &&
    typeof candidate.body === 'object' &&
    typeof candidate.hud === 'object' &&
    typeof candidate.interaction === 'object' &&
    Array.isArray(candidate.interaction?.lines) &&
    typeof candidate.outro === 'object' &&
    Array.isArray(candidate.outro?.lines) &&
    typeof candidate.audio === 'object' &&
    Array.isArray(candidate.audio?.tracks) &&
    typeof candidate.audio?.ducking === 'object' &&
    typeof candidate.output === 'object'
  )
}

function applyJson(): void {
  jsonError.value = null
  let parsed: unknown
  try {
    parsed = JSON.parse(jsonText.value)
  } catch (err) {
    jsonError.value = `${t('templatesView.jsonInvalid')}: ${(err as Error).message}`
    return
  }
  if (!isTemplateShape(parsed)) {
    jsonError.value = t('templatesView.jsonShape')
    return
  }
  const defaults = blankTemplate()
  const candidate = parsed as ReplayTemplate & { speed?: Partial<ReplayTemplate['speed']> }
  const speed = candidate.speed ?? defaults.speed
  candidate.speed = {
    ...defaults.speed,
    ...speed,
    uniform: { ...defaults.speed.uniform, ...(speed.uniform ?? {}) },
    profiles: { ...defaults.speed.profiles, ...(speed.profiles ?? {}) },
    audio: { ...defaults.speed.audio, ...(speed.audio ?? {}) },
  }
  const exists = templates.value.some((item) => item.id === candidate.id)
  selectedId.value = exists ? candidate.id : null
  isNew.value = !exists
  detailIsOverride.value = exists
  draft.value = normalizeTemplate(candidate)
  loaded.value = true
  message.value = t('templatesView.jsonApplied')
}

onMounted(() => {
  void load()
})
</script>

<template>
  <PageHeader
    :eyebrow="t('templatesView.eyebrow')"
    :title="t('templatesView.title')"
    :subtitle="t('templatesView.subtitle')"
  >
    <template #actions>
      <button class="btn" type="button" :disabled="loading" @click="load">
        {{ t('common.refresh') }}
      </button>
      <button class="btn btn-primary" type="button" :disabled="loading" @click="openCreate">
        {{ t('templatesView.newTemplate') }}
      </button>
    </template>
  </PageHeader>

  <div v-if="error" class="notice notice-error">{{ error }}</div>
  <div v-if="message" class="notice">{{ message }}</div>

  <div v-if="loading" class="stack">
    <div class="skeleton" style="height: 260px" />
  </div>

  <div v-else class="template-layout">
    <aside class="card template-list">
      <div class="card-head">
        <h2>{{ t('templatesView.list') }}</h2>
        <span class="spacer" />
        <span class="muted">{{ templates.length }}</span>
      </div>

      <div v-if="createOpen" class="create-panel">
        <strong>{{ t('templatesView.createTitle') }}</strong>
        <p class="muted small">{{ t('templatesView.createHint') }}</p>
        <div class="field">
          <label for="new-template-id">{{ t('templatesView.templateId') }}</label>
          <input
            id="new-template-id"
            v-model="createId"
            class="input mono"
            type="text"
            spellcheck="false"
            placeholder="custom_story"
          />
        </div>
        <div class="field">
          <label for="new-template-name">{{ t('templatesView.templateName') }}</label>
          <input id="new-template-name" v-model="createName" class="input" type="text" />
        </div>
        <p v-if="createError" class="small error-text">{{ createError }}</p>
        <div class="row">
          <button class="btn btn-primary btn-sm" type="button" @click="confirmCreate">
            {{ t('templatesView.create') }}
          </button>
          <button class="btn btn-ghost btn-sm" type="button" @click="cancelCreate">
            {{ t('common.cancel') }}
          </button>
        </div>
      </div>

      <EmptyState
        v-if="templates.length === 0"
        :title="t('templatesView.empty')"
        :description="t('templatesView.emptyHint')"
      />
      <button
        v-for="item in templates"
        :key="item.id"
        class="template-item"
        :class="{ active: item.id === selectedId && !isNew }"
        type="button"
        @click="select(item.id)"
      >
        <div class="row spread">
          <strong>{{ item.name }}</strong>
          <StatusPill
            :label="badgeLabel(item)"
            :tone="item.is_override ? 'info' : 'neutral'"
            :dot="false"
          />
        </div>
        <span class="muted mono small">{{ item.id }} · v{{ item.version }}</span>
        <span class="muted small">
          {{ formatDuration(item.opening_ms) }} ·
          {{ formatDuration(item.interaction_ms) }} ·
          {{ formatDuration(item.outro_ms) }}
        </span>
        <span v-if="item.time_splice_enabled" class="muted small">
          {{ t('templatesView.timeSpliceBadge') }} · {{ item.time_splice_max_segments }}
          {{ t('templatesView.timeSpliceRangeUnit') }}
        </span>
      </button>
    </aside>

    <section class="stack editor">
      <div v-if="detailLoading" class="card">
        <div class="skeleton" style="height: 220px" />
      </div>
      <div v-else-if="!loaded" class="card">
        <EmptyState
          :title="t('templatesView.selectTitle')"
          :description="t('templatesView.selectHint')"
        />
      </div>

      <template v-else>
        <div class="card">
          <div class="card-head">
            <h2>{{ isNew ? t('templatesView.newBadge') : draft.name }}</h2>
            <span class="spacer" />
            <StatusPill
              v-if="isNew"
              :label="t('templatesView.newBadge')"
              tone="warn"
              :dot="false"
            />
            <button class="btn btn-sm" type="button" @click="resetDraft">
              {{ t('templatesView.reset') }}
            </button>
            <button
              v-if="canDelete"
              class="btn btn-danger btn-sm"
              type="button"
              :disabled="deleteBusy"
              @click="openDelete"
            >
              {{ deleteLabel }}
            </button>
            <button
              class="btn btn-primary btn-sm"
              type="button"
              :disabled="saving"
              @click="save"
            >
              {{ saving ? t('common.saving') : t('templatesView.save') }}
            </button>
          </div>
          <p class="muted small">{{ t('templatesView.rawVideoNote') }}</p>

          <div class="form-grid">
            <div class="field">
              <label for="tpl-id">{{ t('templatesView.templateId') }}</label>
              <input
                id="tpl-id"
                v-model="draft.id"
                class="input mono"
                type="text"
                :disabled="!isNew"
              />
              <p class="hint">{{ t('templatesView.idLocked') }}</p>
            </div>
            <div class="field">
              <label for="tpl-name">{{ t('templatesView.name') }}</label>
              <input id="tpl-name" v-model="draft.name" class="input" type="text" />
            </div>
            <div class="field">
              <label for="tpl-version">{{ t('templatesView.version') }}</label>
              <input id="tpl-version" v-model="draft.version" class="input mono" type="text" />
            </div>
            <div class="field field-wide">
              <label for="tpl-description">{{ t('templatesView.description') }}</label>
              <textarea
                id="tpl-description"
                v-model="draft.description"
                class="input description-area"
                rows="3"
              />
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>{{ t('templatesView.cover') }}</h2>
            <span class="spacer" />
            <label class="checkbox inline">
              <input v-model="draft.cover.enabled" type="checkbox" />
              <span>{{ t('templatesView.enabled') }}</span>
            </label>
          </div>
          <p class="muted small">{{ t('templatesView.coverEnabledHint') }}</p>
          <template v-if="draft.cover.enabled">
            <div class="form-grid">
              <div class="field">
                <label for="cover-title">{{ t('templatesView.coverTitleOverride') }}</label>
                <input id="cover-title" v-model="draft.cover.title_override" class="input" type="text" />
              </div>
              <div class="field">
                <label for="cover-subtitle">{{ t('templatesView.coverSubtitleOverride') }}</label>
                <input
                  id="cover-subtitle"
                  v-model="draft.cover.subtitle_override"
                  class="input"
                  type="text"
                />
              </div>
              <div class="field">
                <label for="cover-brand-badge">{{ t('templatesView.coverBrandBadge') }}</label>
                <input id="cover-brand-badge" v-model="draft.cover.brand_badge" class="input" type="text" />
              </div>
              <div class="field">
                <label for="cover-brand-text">{{ t('templatesView.coverBrandText') }}</label>
                <input id="cover-brand-text" v-model="draft.cover.brand_text" class="input" type="text" />
              </div>
              <div class="field">
                <label for="cover-evidence">{{ t('templatesView.coverEvidenceText') }}</label>
                <input
                  id="cover-evidence"
                  v-model="draft.cover.evidence_text"
                  class="input"
                  type="text"
                />
              </div>
              <div class="field">
                <label class="checkbox inline">
                  <input v-model="draft.cover.show_brand" type="checkbox" />
                  <span>{{ t('templatesView.coverShowBrand') }}</span>
                </label>
              </div>
              <div class="field">
                <label class="checkbox inline">
                  <input v-model="draft.cover.show_hero" type="checkbox" />
                  <span>{{ t('templatesView.coverShowHero') }}</span>
                </label>
              </div>
              <div class="field">
                <label class="checkbox inline">
                  <input v-model="draft.cover.show_rank" type="checkbox" />
                  <span>{{ t('templatesView.coverShowRank') }}</span>
                </label>
              </div>
              <div class="field">
                <label class="checkbox inline">
                  <input v-model="draft.cover.show_duration" type="checkbox" />
                  <span>{{ t('templatesView.coverShowDuration') }}</span>
                </label>
              </div>
              <div class="field">
                <label class="checkbox inline">
                  <input v-model="draft.cover.show_date" type="checkbox" />
                  <span>{{ t('templatesView.coverShowDate') }}</span>
                </label>
              </div>
              <div class="field">
                <label class="checkbox inline">
                  <input v-model="draft.cover.show_evidence" type="checkbox" />
                  <span>{{ t('templatesView.coverShowEvidence') }}</span>
                </label>
              </div>
            </div>
            <div class="form-grid">
              <div class="field">
                <label for="cover-bg-top">{{ t('templatesView.coverBackgroundTop') }}</label>
                <div class="color-row">
                  <span
                    class="swatch"
                    :style="{ background: cssColor(draft.cover.background_top) }"
                  />
                  <input
                    id="cover-bg-top"
                    v-model="draft.cover.background_top"
                    class="input mono"
                    type="text"
                  />
                </div>
              </div>
              <div class="field">
                <label for="cover-bg-bottom">{{ t('templatesView.coverBackgroundBottom') }}</label>
                <div class="color-row">
                  <span
                    class="swatch"
                    :style="{ background: cssColor(draft.cover.background_bottom) }"
                  />
                  <input
                    id="cover-bg-bottom"
                    v-model="draft.cover.background_bottom"
                    class="input mono"
                    type="text"
                  />
                </div>
              </div>
              <div class="field">
                <label for="cover-accent">{{ t('templatesView.coverAccentColor') }}</label>
                <div class="color-row">
                  <span class="swatch" :style="{ background: cssColor(draft.cover.accent_color) }" />
                  <input
                    id="cover-accent"
                    v-model="draft.cover.accent_color"
                    class="input mono"
                    type="text"
                  />
                </div>
              </div>
              <div class="field">
                <label for="cover-title-color">{{ t('templatesView.coverTitleColor') }}</label>
                <div class="color-row">
                  <span class="swatch" :style="{ background: cssColor(draft.cover.title_color) }" />
                  <input
                    id="cover-title-color"
                    v-model="draft.cover.title_color"
                    class="input mono"
                    type="text"
                  />
                </div>
              </div>
              <div class="field">
                <label for="cover-text-color">{{ t('templatesView.coverTextColor') }}</label>
                <div class="color-row">
                  <span class="swatch" :style="{ background: cssColor(draft.cover.text_color) }" />
                  <input
                    id="cover-text-color"
                    v-model="draft.cover.text_color"
                    class="input mono"
                    type="text"
                  />
                </div>
              </div>
              <div class="field">
                <label for="cover-footer-color">{{ t('templatesView.coverFooterColor') }}</label>
                <div class="color-row">
                  <span class="swatch" :style="{ background: cssColor(draft.cover.footer_color) }" />
                  <input
                    id="cover-footer-color"
                    v-model="draft.cover.footer_color"
                    class="input mono"
                    type="text"
                  />
                </div>
              </div>
            </div>
          </template>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>{{ t('templatesView.opening') }}</h2>
            <span class="spacer" />
            <label class="checkbox inline">
              <input v-model="draft.opening.enabled" type="checkbox" />
              <span>{{ t('templatesView.enabled') }}</span>
            </label>
          </div>
          <div class="form-grid">
            <div class="field">
              <label for="opening-duration">{{ t('templatesView.duration') }}</label>
              <input
                id="opening-duration"
                v-model.number="draft.opening.duration_ms"
                class="input"
                type="number"
                min="1000"
                max="15000"
                step="100"
              />
            </div>
            <div class="field">
              <label for="opening-background">{{ t('templatesView.background') }}</label>
              <select id="opening-background" v-model="draft.opening.background" class="select">
                <option value="game_frame">{{ t('templatesView.backgroundGameFrame') }}</option>
                <option value="color">{{ t('templatesView.backgroundColorOption') }}</option>
              </select>
            </div>
            <div class="field">
              <label for="opening-color">{{ t('templatesView.backgroundColor') }}</label>
              <div class="color-row">
                <span class="swatch" :style="{ background: cssColor(draft.opening.background_color) }" />
                <input id="opening-color" v-model="draft.opening.background_color" class="input mono" type="text" />
              </div>
            </div>
            <div class="field">
              <label for="opening-dim">{{ t('templatesView.dim') }}</label>
              <input
                id="opening-dim"
                v-model.number="draft.opening.dim"
                class="input"
                type="number"
                min="0"
                max="0.95"
                step="0.01"
              />
            </div>
            <div class="field">
              <label for="opening-blur">{{ t('templatesView.blur') }}</label>
              <input
                id="opening-blur"
                v-model.number="draft.opening.blur"
                class="input"
                type="number"
                min="0"
                max="40"
                step="0.5"
              />
            </div>
            <div class="field">
              <label for="opening-offset">{{ t('templatesView.blockOffset') }}</label>
              <input
                id="opening-offset"
                v-model.number="draft.opening.block_offset_y"
                class="input"
                type="number"
                min="-900"
                max="900"
                step="10"
              />
            </div>
            <div class="field">
              <label for="opening-fade-in">{{ t('templatesView.fadeIn') }}</label>
              <input
                id="opening-fade-in"
                v-model.number="draft.opening.fade_in_ms"
                class="input"
                type="number"
                min="0"
                max="5000"
                step="50"
              />
            </div>
            <div class="field">
              <label for="opening-fade-out">{{ t('templatesView.fadeOut') }}</label>
              <input
                id="opening-fade-out"
                v-model.number="draft.opening.fade_out_ms"
                class="input"
                type="number"
                min="0"
                max="5000"
                step="50"
              />
            </div>
            <div class="field">
              <label for="opening-brand">{{ t('templatesView.brandImage') }}</label>
              <input
                id="opening-brand"
                :value="draft.opening.brand_image ?? ''"
                class="input mono"
                type="text"
                placeholder="D:\\assets\\logo.png"
                @input="draft.opening.brand_image = ($event.target as HTMLInputElement).value"
              />
            </div>
            <div class="field">
              <label for="opening-brand-position">{{ t('templatesView.brandPosition') }}</label>
              <select
                id="opening-brand-position"
                v-model="draft.opening.brand_position"
                class="select"
              >
                <option value="top-left">top-left</option>
                <option value="top-right">top-right</option>
                <option value="bottom-left">bottom-left</option>
                <option value="bottom-right">bottom-right</option>
              </select>
            </div>
          </div>

          <div class="line-list">
            <div class="row spread">
              <strong>{{ t('templatesView.lines') }}</strong>
              <button class="btn btn-ghost btn-sm" type="button" @click="addLine('opening')">
                {{ t('templatesView.addLine') }}
              </button>
            </div>
            <div v-for="(line, index) in draft.opening.lines" :key="`opening-${index}`" class="line-row">
              <input v-model="line.text" class="input" type="text" :aria-label="t('templatesView.lineText')" />
              <input
                v-model.number="line.size"
                class="input"
                type="number"
                min="8"
                max="320"
                :aria-label="t('templatesView.lineSize')"
              />
              <div class="color-row">
                <span class="swatch" :style="{ background: cssColor(line.color) }" />
                <input v-model="line.color" class="input mono" type="text" :aria-label="t('templatesView.lineColor')" />
              </div>
              <label class="checkbox inline">
                <input v-model="line.bold" type="checkbox" />
                <span>{{ t('templatesView.lineBold') }}</span>
              </label>
              <button
                class="btn btn-ghost btn-sm"
                type="button"
                :disabled="draft.opening.lines.length <= 1"
                @click="removeLine('opening', index)"
              >
                ×
              </button>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>{{ t('templatesView.interaction') }}</h2>
            <span class="spacer" />
            <label class="checkbox inline">
              <input v-model="draft.interaction.enabled" type="checkbox" />
              <span>{{ t('templatesView.enabled') }}</span>
            </label>
          </div>
          <div class="form-grid">
            <div class="field">
              <label for="interaction-duration">{{ t('templatesView.duration') }}</label>
              <input
                id="interaction-duration"
                v-model.number="draft.interaction.duration_ms"
                class="input"
                type="number"
                min="300"
                max="8000"
                step="50"
              />
            </div>
            <div class="field">
              <label for="interaction-background">{{ t('templatesView.background') }}</label>
              <select
                id="interaction-background"
                v-model="draft.interaction.background"
                class="select"
              >
                <option value="last_frame">{{ t('templatesView.backgroundLastFrame') }}</option>
                <option value="color">{{ t('templatesView.backgroundColorOption') }}</option>
              </select>
            </div>
            <div class="field">
              <label for="interaction-dim">{{ t('templatesView.dim') }}</label>
              <input
                id="interaction-dim"
                v-model.number="draft.interaction.dim"
                class="input"
                type="number"
                min="0"
                max="0.95"
                step="0.01"
              />
            </div>
            <div class="field">
              <label for="interaction-fade-in">{{ t('templatesView.fadeIn') }}</label>
              <input
                id="interaction-fade-in"
                v-model.number="draft.interaction.fade_in_ms"
                class="input"
                type="number"
                min="0"
                max="3000"
                step="50"
              />
            </div>
            <div class="field">
              <label for="interaction-fade-out">{{ t('templatesView.fadeOut') }}</label>
              <input
                id="interaction-fade-out"
                v-model.number="draft.interaction.fade_out_ms"
                class="input"
                type="number"
                min="0"
                max="3000"
                step="50"
              />
            </div>
          </div>
          <div class="line-list">
            <div class="row spread">
              <strong>{{ t('templatesView.lines') }}</strong>
              <button class="btn btn-ghost btn-sm" type="button" @click="addLine('interaction')">
                {{ t('templatesView.addLine') }}
              </button>
            </div>
            <div
              v-for="(line, index) in draft.interaction.lines"
              :key="`interaction-${index}`"
              class="line-row"
            >
              <input v-model="line.text" class="input" type="text" :aria-label="t('templatesView.lineText')" />
              <input
                v-model.number="line.size"
                class="input"
                type="number"
                min="8"
                max="320"
                :aria-label="t('templatesView.lineSize')"
              />
              <div class="color-row">
                <span class="swatch" :style="{ background: cssColor(line.color) }" />
                <input v-model="line.color" class="input mono" type="text" :aria-label="t('templatesView.lineColor')" />
              </div>
              <label class="checkbox inline">
                <input v-model="line.bold" type="checkbox" />
                <span>{{ t('templatesView.lineBold') }}</span>
              </label>
              <button
                class="btn btn-ghost btn-sm"
                type="button"
                :disabled="draft.interaction.lines.length <= 1"
                @click="removeLine('interaction', index)"
              >
                ×
              </button>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>{{ t('templatesView.outro') }}</h2>
            <span class="spacer" />
            <label class="checkbox inline">
              <input v-model="draft.outro.enabled" type="checkbox" />
              <span>{{ t('templatesView.enabled') }}</span>
            </label>
          </div>
          <div class="form-grid">
            <div class="field">
              <label for="outro-mode">{{ t('templatesView.outroMode') }}</label>
              <select id="outro-mode" v-model="draft.outro.mode" class="select">
                <option value="generated">{{ t('templatesView.outroGenerated') }}</option>
                <option value="image">{{ t('templatesView.outroImage') }}</option>
                <option value="video">{{ t('templatesView.outroVideo') }}</option>
              </select>
            </div>
            <div v-if="draft.outro.mode === 'image' || draft.outro.mode === 'video'" class="field">
              <label for="outro-asset">{{ t('templatesView.outroAsset') }}</label>
              <input
                id="outro-asset"
                :value="draft.outro.asset_path ?? ''"
                class="input mono"
                type="text"
                @input="draft.outro.asset_path = ($event.target as HTMLInputElement).value"
              />
            </div>
            <div class="field">
              <label for="outro-duration">{{ t('templatesView.duration') }}</label>
              <input
                id="outro-duration"
                v-model.number="draft.outro.duration_ms"
                class="input"
                type="number"
                min="500"
                max="60000"
                step="100"
              />
            </div>
            <div class="field">
              <label for="outro-fade">{{ t('templatesView.fadeOut') }}</label>
              <input
                id="outro-fade"
                v-model.number="draft.outro.fade_out_ms"
                class="input"
                type="number"
                min="0"
                max="10000"
                step="50"
              />
            </div>
            <div class="field">
              <label for="outro-dim">{{ t('templatesView.dim') }}</label>
              <input
                id="outro-dim"
                v-model.number="draft.outro.dim"
                class="input"
                type="number"
                min="0"
                max="0.95"
                step="0.01"
              />
            </div>
          </div>
          <div class="line-list">
            <div class="row spread">
              <strong>{{ t('templatesView.lines') }}</strong>
              <button class="btn btn-ghost btn-sm" type="button" @click="addLine('outro')">
                {{ t('templatesView.addLine') }}
              </button>
            </div>
            <div v-for="(line, index) in draft.outro.lines" :key="`outro-${index}`" class="line-row">
              <input v-model="line.text" class="input" type="text" :aria-label="t('templatesView.lineText')" />
              <input
                v-model.number="line.size"
                class="input"
                type="number"
                min="8"
                max="320"
                :aria-label="t('templatesView.lineSize')"
              />
              <div class="color-row">
                <span class="swatch" :style="{ background: cssColor(line.color) }" />
                <input v-model="line.color" class="input mono" type="text" :aria-label="t('templatesView.lineColor')" />
              </div>
              <label class="checkbox inline">
                <input v-model="line.bold" type="checkbox" />
                <span>{{ t('templatesView.lineBold') }}</span>
              </label>
              <button
                class="btn btn-ghost btn-sm"
                type="button"
                :disabled="draft.outro.lines.length <= 1"
                @click="removeLine('outro', index)"
              >
                ×
              </button>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>{{ t('templatesView.hud') }}</h2>
            <span class="spacer" />
            <label class="checkbox inline">
              <input v-model="draft.hud.enabled" type="checkbox" />
              <span>{{ t('templatesView.hudEnabled') }}</span>
            </label>
          </div>
          <div class="form-grid">
            <div class="field">
              <label for="hud-position">{{ t('templatesView.hudPosition') }}</label>
              <select id="hud-position" v-model="draft.hud.position" class="select">
                <option value="top-left">top-left</option>
                <option value="top-right">top-right</option>
                <option value="bottom-left">bottom-left</option>
                <option value="bottom-right">bottom-right</option>
              </select>
            </div>
            <div class="field">
              <label for="hud-opacity">{{ t('templatesView.hudOpacity') }}</label>
              <input
                id="hud-opacity"
                v-model.number="draft.hud.opacity"
                class="input"
                type="number"
                min="0"
                max="1"
                step="0.05"
              />
            </div>
            <div class="field">
              <label for="hud-size">{{ t('templatesView.hudSize') }}</label>
              <input
                id="hud-size"
                v-model.number="draft.hud.size"
                class="input"
                type="number"
                min="10"
                max="80"
                step="1"
              />
            </div>
            <div class="field">
              <label for="hud-margin">{{ t('templatesView.hudMargin') }}</label>
              <input
                id="hud-margin"
                v-model.number="draft.hud.margin_px"
                class="input"
                type="number"
                min="0"
                max="400"
                step="2"
              />
            </div>
            <div class="field">
              <label for="hud-color">{{ t('templatesView.hudColor') }}</label>
              <div class="color-row">
                <span class="swatch" :style="{ background: cssColor(draft.hud.color) }" />
                <input id="hud-color" v-model="draft.hud.color" class="input mono" type="text" />
              </div>
            </div>
          </div>
          <div class="row wrap">
            <label class="checkbox inline">
              <input v-model="draft.hud.fields.nickname" type="checkbox" />
              <span>{{ t('templatesView.hudNickname') }}</span>
            </label>
            <label class="checkbox inline">
              <input v-model="draft.hud.fields.date" type="checkbox" />
              <span>{{ t('templatesView.hudDate') }}</span>
            </label>
            <label class="checkbox inline">
              <input v-model="draft.hud.fields.match_no" type="checkbox" />
              <span>{{ t('templatesView.hudMatchNo') }}</span>
            </label>
            <label class="checkbox inline">
              <input v-model="draft.hud.fields.brand" type="checkbox" />
              <span>{{ t('templatesView.hudBrand') }}</span>
            </label>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>{{ t('templatesView.audio') }}</h2>
          </div>
          <div class="form-grid">
            <div class="field">
              <label for="audio-lufs">{{ t('templatesView.targetLufs') }}</label>
              <input
                id="audio-lufs"
                v-model.number="draft.audio.target_lufs"
                class="input"
                type="number"
                min="-40"
                max="-5"
                step="0.5"
              />
            </div>
            <div class="field">
              <label for="audio-peak">{{ t('templatesView.truePeak') }}</label>
              <input
                id="audio-peak"
                v-model.number="draft.audio.true_peak_db"
                class="input"
                type="number"
                min="-9"
                max="0"
                step="0.1"
              />
            </div>
            <div class="field">
              <label for="audio-bitrate">{{ t('templatesView.bitrate') }}</label>
              <input id="audio-bitrate" v-model="draft.audio.bitrate" class="input mono" type="text" />
            </div>
            <div class="field">
              <label for="audio-lra">{{ t('templatesView.lra') }}</label>
              <input
                id="audio-lra"
                v-model.number="draft.audio.lra"
                class="input"
                type="number"
                min="1"
                max="50"
                step="0.5"
              />
            </div>
            <div class="field">
              <label for="audio-sr">{{ t('templatesView.sampleRate') }}</label>
              <input
                id="audio-sr"
                v-model.number="draft.audio.sample_rate"
                class="input"
                type="number"
                min="32000"
                max="192000"
                step="1000"
              />
            </div>
          </div>

          <div class="line-list">
            <strong>{{ t('templatesView.tracks') }}</strong>
            <div v-for="track in draft.audio.tracks" :key="track.id" class="track-row">
              <div class="row spread">
                <span class="mono">{{ track.id }}</span>
                <span class="muted small">{{ track.kind }}</span>
                <label v-if="track.kind !== 'bgm'" class="checkbox inline">
                  <input v-model="track.enabled" type="checkbox" />
                  <span>{{ t('templatesView.trackEnabled') }}</span>
                </label>
                <span v-else class="muted small">{{ t('templatesView.trackBgmHint') }}</span>
              </div>
              <div class="field" v-if="track.kind === 'voice'">
                <label :for="`track-path-${track.id}`">{{ t('templatesView.trackPath') }}</label>
                <input
                  :id="`track-path-${track.id}`"
                  :value="track.path ?? ''"
                  class="input mono"
                  type="text"
                  @input="track.path = ($event.target as HTMLInputElement).value"
                />
              </div>
              <div class="form-grid">
                <div class="field">
                  <label :for="`track-volume-${track.id}`">{{ t('templatesView.trackVolume') }}</label>
                  <input
                    :id="`track-volume-${track.id}`"
                    v-model.number="track.volume"
                    class="input"
                    type="number"
                    min="0"
                    max="2"
                    step="0.01"
                  />
                </div>
                <div class="field">
                  <label :for="`track-start-${track.id}`">{{ t('templatesView.trackStart') }}</label>
                  <input
                    :id="`track-start-${track.id}`"
                    v-model.number="track.start_ms"
                    class="input"
                    type="number"
                    min="0"
                    step="100"
                  />
                </div>
                <div class="field">
                  <label :for="`track-end-${track.id}`">{{ t('templatesView.trackEnd') }}</label>
                  <input
                    :id="`track-end-${track.id}`"
                    class="input"
                    type="number"
                    min="0"
                    step="100"
                    :value="track.end_ms ?? ''"
                    @input="setEndMs(track, $event)"
                  />
                </div>
                <div class="field">
                  <label :for="`track-fade-in-${track.id}`">{{ t('templatesView.fadeIn') }}</label>
                  <input
                    :id="`track-fade-in-${track.id}`"
                    v-model.number="track.fade_in_ms"
                    class="input"
                    type="number"
                    min="0"
                    step="100"
                  />
                </div>
                <div class="field">
                  <label :for="`track-fade-out-${track.id}`">{{ t('templatesView.fadeOut') }}</label>
                  <input
                    :id="`track-fade-out-${track.id}`"
                    v-model.number="track.fade_out_ms"
                    class="input"
                    type="number"
                    min="0"
                    step="100"
                  />
                </div>
              </div>
              <div class="row wrap">
                <label class="checkbox inline">
                  <input v-model="track.loop" type="checkbox" />
                  <span>{{ t('templatesView.trackLoop') }}</span>
                </label>
                <label class="checkbox inline">
                  <input v-model="track.ducking" type="checkbox" />
                  <span>{{ t('templatesView.trackDucking') }}</span>
                </label>
              </div>
            </div>
          </div>

          <div class="form-grid">
            <div class="field">
              <label for="ducking-enabled">{{ t('templatesView.ducking') }}</label>
              <label class="checkbox inline">
                <input id="ducking-enabled" v-model="draft.audio.ducking.enabled" type="checkbox" />
                <span>{{ t('templatesView.enabled') }}</span>
              </label>
            </div>
            <div class="field">
              <label for="ducking-threshold">{{ t('templatesView.duckThreshold') }}</label>
              <input
                id="ducking-threshold"
                v-model.number="draft.audio.ducking.threshold"
                class="input"
                type="number"
                min="0.001"
                max="1"
                step="0.005"
              />
            </div>
            <div class="field">
              <label for="ducking-ratio">{{ t('templatesView.duckRatio') }}</label>
              <input
                id="ducking-ratio"
                v-model.number="draft.audio.ducking.ratio"
                class="input"
                type="number"
                min="1"
                max="20"
                step="0.5"
              />
            </div>
            <div class="field">
              <label for="ducking-attack">{{ t('templatesView.duckAttack') }}</label>
              <input
                id="ducking-attack"
                v-model.number="draft.audio.ducking.attack_ms"
                class="input"
                type="number"
                min="0"
                max="2000"
                step="10"
              />
            </div>
            <div class="field">
              <label for="ducking-release">{{ t('templatesView.duckRelease') }}</label>
              <input
                id="ducking-release"
                v-model.number="draft.audio.ducking.release_ms"
                class="input"
                type="number"
                min="0"
                max="5000"
                step="50"
              />
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>{{ t('templatesView.output') }}</h2>
          </div>
          <div class="form-grid">
            <div class="field">
              <label for="output-encoder">{{ t('templatesView.encoder') }}</label>
              <select id="output-encoder" v-model="draft.output.encoder" class="select">
                <option value="auto">auto</option>
                <option value="h264_nvenc">h264_nvenc</option>
                <option value="libx264">libx264</option>
              </select>
            </div>
            <div class="field">
              <label for="output-fps">{{ t('templatesView.fps') }}</label>
              <input
                id="output-fps"
                v-model.number="draft.output.fps"
                class="input"
                type="number"
                min="24"
                max="60"
                step="1"
              />
            </div>
            <div class="field">
              <label for="output-bitrate">{{ t('templatesView.videoBitrate') }}</label>
              <input
                id="output-bitrate"
                v-model.number="draft.output.video_bitrate_mbps"
                class="input"
                type="number"
                min="1"
                max="50"
                step="0.5"
              />
            </div>
            <div class="field">
              <label for="output-max-bitrate">{{ t('templatesView.maxBitrate') }}</label>
              <input
                id="output-max-bitrate"
                v-model.number="draft.output.max_bitrate_mbps"
                class="input"
                type="number"
                min="1"
                max="60"
                step="0.5"
              />
            </div>
            <div class="field">
              <label for="output-fade">{{ t('templatesView.fadeToBlack') }}</label>
              <input
                id="output-fade"
                v-model.number="draft.output.fade_to_black_ms"
                class="input"
                type="number"
                min="0"
                max="10000"
                step="50"
              />
            </div>
            <div class="field">
              <label for="output-pixel">{{ t('templatesView.pixelFormat') }}</label>
              <select id="output-pixel" v-model="draft.output.pixel_format" class="select">
                <option value="yuv420p">yuv420p</option>
                <option value="yuv420p10le">yuv420p10le</option>
              </select>
            </div>
          </div>
          <p class="muted small">{{ t('templatesView.resolutionHint') }}</p>
          <div class="form-grid">
            <div class="field">
              <label for="output-width">width</label>
              <input
                id="output-width"
                v-model.number="draft.output.width"
                class="input"
                type="number"
                min="320"
                max="3840"
                step="2"
              />
            </div>
            <div class="field">
              <label for="output-height">height</label>
              <input
                id="output-height"
                v-model.number="draft.output.height"
                class="input"
                type="number"
                min="240"
                max="2160"
                step="2"
              />
            </div>
          </div>
          <label class="checkbox inline">
            <input v-model="draft.output.allow_upscale" type="checkbox" />
            <span>{{ t('templatesView.allowUpscale') }}</span>
          </label>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>{{ t('templatesView.speedTitle') }}</h2>
            <span class="spacer" />
            <label class="checkbox inline">
              <input
                v-model="draft.speed.uniform.enabled"
                type="checkbox"
                @change="syncSpeedMode('uniform')"
              />
              <span>{{ t('templatesView.speedUniformEnabled') }}</span>
            </label>
            <label class="checkbox inline">
              <input
                v-model="draft.speed.enabled"
                type="checkbox"
                @change="syncSpeedMode('segmented')"
              />
              <span>{{ t('templatesView.speedEnabled') }}</span>
            </label>
            <label class="checkbox inline">
              <input
                v-model="draft.time_splice.enabled"
                type="checkbox"
                @change="syncTimeSpliceMode"
              />
              <span>{{ t('templatesView.timeSpliceEnabled') }}</span>
            </label>
          </div>
          <p v-if="draft.time_splice.enabled" class="muted small">
            {{ t('templatesView.timeSpliceHint') }}
          </p>
          <p v-else-if="draft.speed.uniform.enabled" class="muted small">
            {{ t('templatesView.speedUniformHint') }}
          </p>
          <p v-else-if="draft.speed.enabled" class="muted small">
            {{ t('templatesView.speedHint') }}
          </p>
          <p v-else class="muted small">{{ t('templatesView.speedModeRequired') }}</p>
          <div v-if="draft.speed.uniform.enabled" class="form-grid speed-uniform-grid">
            <div class="field">
              <label for="speed-uniform-value">{{ t('templatesView.speedUniformSpeed') }}</label>
              <input
                id="speed-uniform-value"
                v-model.number="draft.speed.uniform.speed"
                class="input"
                type="number"
                min="1"
                max="8"
                step="0.25"
              />
            </div>
          </div>
          <fieldset v-if="draft.time_splice.enabled" class="speed-fields">
            <p class="muted small">{{ t('templatesView.timeSpliceMutexNote') }}</p>
            <div class="form-grid">
              <div class="field">
                <label for="time-splice-max-segments">
                  {{ t('templatesView.timeSpliceMaxSegments') }}
                </label>
                <input
                  id="time-splice-max-segments"
                  v-model.number="draft.time_splice.max_segments"
                  class="input"
                  type="number"
                  min="1"
                  max="16"
                  step="1"
                />
              </div>
              <div class="field">
                <label for="time-splice-gap-mode">
                  {{ t('templatesView.timeSpliceDefaultGapMode') }}
                </label>
                <select
                  id="time-splice-gap-mode"
                  v-model="draft.time_splice.default_gap_mode"
                  class="select"
                >
                  <option value="FAST_FORWARD">
                    {{ t('templatesView.timeSpliceFastForward') }}
                  </option>
                  <option value="REMOVE">{{ t('templatesView.timeSpliceRemove') }}</option>
                </select>
              </div>
              <div class="field">
                <label for="time-splice-gap-speed">
                  {{ t('templatesView.timeSpliceDefaultGapSpeed') }}
                </label>
                <input
                  id="time-splice-gap-speed"
                  v-model.number="draft.time_splice.default_gap_speed"
                  class="input"
                  type="number"
                  min="1.1"
                  max="8"
                  step="0.1"
                  :disabled="draft.time_splice.default_gap_mode === 'REMOVE'"
                />
              </div>
            </div>
            <p class="muted small">{{ t('templatesView.timeSpliceConfigHint') }}</p>
          </fieldset>
          <fieldset v-if="draft.speed.enabled" class="speed-fields">
          <div class="form-grid">
            <div class="field">
              <label for="speed-strategy">{{ t('templatesView.speedStrategy') }}</label>
              <select id="speed-strategy" v-model="draft.speed.strategy" class="select">
                <option value="TARGET_DURATION">{{ t('templatesView.strategyTarget') }}</option>
                <option value="CONTENT_FIRST">{{ t('templatesView.strategyContent') }}</option>
              </select>
            </div>
            <div class="field">
              <label for="speed-target">{{ t('templatesView.speedTargetMinutes') }}</label>
              <input
                id="speed-target"
                v-model.number="targetMinutes"
                class="input"
                type="number"
                min="0"
                max="240"
                step="1"
              />
              <p class="hint">{{ t('templatesView.speedTargetHint') }}</p>
            </div>
            <div class="field">
              <label for="speed-max">{{ t('templatesView.speedMax') }}</label>
              <input
                id="speed-max"
                v-model.number="draft.speed.max_speed"
                class="input"
                type="number"
                min="1"
                max="8"
                step="0.5"
              />
            </div>
            <div class="field">
              <label for="speed-context-before">{{ t('templatesView.speedContextBefore') }}</label>
              <input
                id="speed-context-before"
                v-model.number="draft.speed.context_before_ms"
                class="input"
                type="number"
                min="0"
                max="30000"
                step="500"
              />
            </div>
            <div class="field">
              <label for="speed-context-after">{{ t('templatesView.speedContextAfter') }}</label>
              <input
                id="speed-context-after"
                v-model.number="draft.speed.context_after_ms"
                class="input"
                type="number"
                min="0"
                max="30000"
                step="500"
              />
            </div>
            <div class="field">
              <label for="speed-thinking">{{ t('templatesView.speedThinking') }}</label>
              <input
                id="speed-thinking"
                v-model.number="draft.speed.thinking_after_ms"
                class="input"
                type="number"
                min="1000"
                max="120000"
                step="1000"
              />
            </div>
            <div class="field">
              <label for="speed-idle">{{ t('templatesView.speedIdle') }}</label>
              <input
                id="speed-idle"
                v-model.number="draft.speed.idle_after_ms"
                class="input"
                type="number"
                min="1000"
                max="600000"
                step="1000"
              />
            </div>
            <div class="field">
              <label for="speed-result">{{ t('templatesView.speedResultHold') }}</label>
              <input
                id="speed-result"
                v-model.number="draft.speed.result_hold_ms"
                class="input"
                type="number"
                min="1000"
                max="30000"
                step="500"
              />
            </div>
          </div>
          <div class="row wrap">
            <label class="checkbox inline">
              <input v-model="draft.speed.protect_key_events" type="checkbox" />
              <span>{{ t('templatesView.speedProtectKeys') }}</span>
            </label>
            <label class="checkbox inline">
              <input v-model="draft.speed.protect_combats" type="checkbox" />
              <span>{{ t('templatesView.speedProtectCombats') }}</span>
            </label>
          </div>

          <div class="line-list">
            <div class="row spread">
              <strong>{{ t('templatesView.speedProfiles') }}</strong>
              <span class="muted small">{{ t('templatesView.speedProfilesHint') }}</span>
            </div>
            <div class="form-grid">
              <div class="field">
                <label for="speed-key-recruit">{{ t('templatesView.speedKeyRecruit') }}</label>
                <input
                  id="speed-key-recruit"
                  v-model.number="draft.speed.profiles.key_recruit"
                  class="input"
                  type="number"
                  min="1"
                  max="1.5"
                  step="0.1"
                />
              </div>
              <div class="field">
                <label for="speed-recruit">{{ t('templatesView.speedRecruit') }}</label>
                <input
                  id="speed-recruit"
                  v-model.number="draft.speed.profiles.recruit"
                  class="input"
                  type="number"
                  min="1.5"
                  max="3"
                  step="0.1"
                />
              </div>
              <div class="field">
                <label for="speed-thinking-speed">{{ t('templatesView.speedThinkingSpeed') }}</label>
                <input
                  id="speed-thinking-speed"
                  v-model.number="draft.speed.profiles.thinking"
                  class="input"
                  type="number"
                  min="2"
                  max="5"
                  step="0.1"
                />
              </div>
              <div class="field">
                <label for="speed-idle-speed">{{ t('templatesView.speedIdleSpeed') }}</label>
                <input
                  id="speed-idle-speed"
                  v-model.number="draft.speed.profiles.idle"
                  class="input"
                  type="number"
                  min="3"
                  max="8"
                  step="0.1"
                />
              </div>
              <div class="field">
                <label for="speed-result-speed">{{ t('templatesView.speedResultSpeed') }}</label>
                <input
                  id="speed-result-speed"
                  v-model.number="draft.speed.profiles.result"
                  class="input"
                  type="number"
                  min="1"
                  max="1.5"
                  step="0.1"
                />
              </div>
              <div class="field">
                <label>{{ t('templatesView.speedCombatFixed') }}</label>
                <input class="input" type="text" value="1.0x" disabled />
              </div>
            </div>
          </div>

          <div class="line-list">
            <strong>{{ t('templatesView.speedAudioTitle') }}</strong>
            <div class="form-grid">
              <div class="field">
                <label for="speed-duck-from">{{ t('templatesView.speedDuckFrom') }}</label>
                <input
                  id="speed-duck-from"
                  v-model.number="draft.speed.audio.duck_from_speed"
                  class="input"
                  type="number"
                  min="1"
                  max="8"
                  step="0.5"
                />
              </div>
              <div class="field">
                <label for="speed-duck-db">{{ t('templatesView.speedDuckDb') }}</label>
                <input
                  id="speed-duck-db"
                  v-model.number="draft.speed.audio.duck_db"
                  class="input"
                  type="number"
                  min="-24"
                  max="0"
                  step="1"
                />
              </div>
              <div class="field">
                <label for="speed-mute-from">{{ t('templatesView.speedMuteFrom') }}</label>
                <input
                  id="speed-mute-from"
                  v-model.number="draft.speed.audio.mute_from_speed"
                  class="input"
                  type="number"
                  min="1"
                  max="8"
                  step="0.5"
                />
              </div>
            </div>
          </div>
          </fieldset>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>{{ t('templatesView.jsonTitle') }}</h2>
            <span class="spacer" />
            <button class="btn btn-sm" type="button" @click="toggleJson">
              {{ jsonOpen ? t('common.cancel') : t('templatesView.jsonOpen') }}
            </button>
          </div>
          <p class="muted small">{{ t('templatesView.jsonHint') }}</p>
          <template v-if="jsonOpen">
            <textarea v-model="jsonText" class="input mono json-area" spellcheck="false" rows="18" />
            <p v-if="jsonError" class="small error-text">{{ jsonError }}</p>
            <div class="row">
              <button class="btn btn-sm" type="button" @click="applyJson">
                {{ t('templatesView.jsonApply') }}
              </button>
            </div>
          </template>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>{{ t('templatesView.analysisTitle') }}</h2>
            <span class="spacer" />
            <StatusPill :label="t('templatesView.analysisBadge')" tone="warn" :dot="false" />
          </div>
          <p class="muted small">{{ t('templatesView.analysisBody') }}</p>
        </div>
      </template>
    </section>
  </div>

  <ConfirmDialog
    :open="deleteState !== 'none'"
    :title="t('templatesView.deleteTitle')"
    :message="deleteState === 'revert'
      ? t('templatesView.deleteBuiltinMessage')
      : t('templatesView.deleteCustomMessage')"
    :cancel-label="t('common.cancel')"
    :confirm-label="deleteBusy ? t('templatesView.deleting') : t('templatesView.confirmDelete')"
    :busy="deleteBusy"
    @cancel="deleteState = 'none'"
    @confirm="confirmDelete"
  />
</template>

<style scoped>
.template-layout {
  display: grid;
  grid-template-columns: 300px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}
.template-list {
  display: grid;
  gap: 8px;
  position: sticky;
  top: 16px;
}
.template-item {
  display: grid;
  gap: 4px;
  width: 100%;
  padding: 10px 12px;
  text-align: left;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel-2);
  color: var(--text);
  cursor: pointer;
}
.template-item:hover {
  border-color: var(--border-strong);
}
.template-item.active {
  border-color: var(--accent);
  background: var(--accent-soft);
}
.create-panel {
  display: grid;
  gap: 10px;
  padding: 12px;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-sm);
}
.editor {
  gap: 16px;
}
.line-list {
  display: grid;
  gap: 10px;
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
}
.line-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 90px 190px auto auto;
  gap: 8px;
  align-items: center;
}
.track-row {
  display: grid;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: rgba(255, 255, 255, 0.02);
}
.color-row {
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr);
  gap: 8px;
  align-items: center;
}
.field-wide {
  grid-column: 1 / -1;
}
.description-area {
  width: 100%;
  min-height: 84px;
  resize: vertical;
  line-height: 1.5;
}
.swatch {
  width: 20px;
  height: 20px;
  border-radius: 4px;
  border: 1px solid var(--border-strong);
}
.checkbox.inline {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.speed-fields {
  border: 0;
  margin: 0;
  padding: 0;
}
.speed-uniform-grid {
  margin-top: 12px;
}
.row.wrap {
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 12px;
}
.small {
  font-size: 12px;
}
.error-text {
  color: var(--red);
}
.json-area {
  width: 100%;
  margin-top: 10px;
  resize: vertical;
  line-height: 1.5;
}
@media (max-width: 1080px) {
  .template-layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .template-list {
    position: static;
  }
  .line-row {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
